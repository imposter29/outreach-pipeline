"""Stage 2 — Prospeo: find C-suite / VP decision makers per company.

Docs: https://prospeo.io/api-docs/search-person
Endpoint: POST https://api.prospeo.io/search-person
Auth: header "X-KEY": PROSPEO_API_KEY.

Request body shape:
    {"page": 1,
     "filters": {"company": {"websites": {"include": ["domain.com"]}},
                 "person_seniority": {"include": ["Founder/Owner","C-Level","VP"]}}}
Response shape:
    {"error": false,
     "results": [{"person": {"name","job_title","linkedin_url","person_id"},
                  "company": {"name","website"}}],
     "pagination": {"current_page","total_page","total_count"}}
"""

from utils import get_key, log, rate_limit, safe_request

PROSPEO_SEARCH_PERSON_URL = "https://api.prospeo.io/search-person"

# Seniority levels Prospeo recognizes that we treat as decision makers.
# Valid enum: Founder/Owner, C-Suite, Partner, Vice President, Head,
# Director, Manager, Senior, Entry, Intern.
DECISION_MAKER_SENIORITY = ["Founder/Owner", "C-Suite", "Vice President"]

# How many decision-maker pages to pull per company (keeps credit use sane).
MAX_PAGES_PER_COMPANY = 1

# Cap real decision makers kept per company. Stage 3 enriches each kept
# contact (a paid Prospeo call), so this directly bounds credit spend.
MAX_CONTACTS_PER_COMPANY = 2

# Titles that pass the seniority filter but are not real decision makers.
EXCLUDE_TITLE_KEYWORDS = (
    "assistant",
    "chief of staff",
    "secretary",
    "intern",
    "executive assistant",
)


def _is_excluded_title(title):
    """True for support roles we don't want to email despite seniority."""
    if not title:
        return False
    low = title.lower()
    return any(keyword in low for keyword in EXCLUDE_TITLE_KEYWORDS)


def _build_contact(result, domain):
    """Map a raw search-person result into our normalized contact dict."""
    person = result.get("person") if isinstance(result, dict) else None
    person = person if isinstance(person, dict) else {}
    company = result.get("company") if isinstance(result, dict) else None
    company = company if isinstance(company, dict) else {}

    name = person.get("name") or ""
    if not name:
        first = person.get("first_name") or ""
        last = person.get("last_name") or ""
        name = f"{first} {last}".strip()

    return {
        "name": name,
        "title": person.get("job_title") or person.get("current_job_title") or "",
        "linkedin_url": person.get("linkedin_url") or "",
        "company": company.get("name") or domain,
        "domain": domain,
        # Internal: used by Stage 3 to enrich without re-resolving the person.
        "person_id": person.get("person_id") or "",
    }


def find_decision_makers(domains):
    """Return decision-maker contact dicts across all ``domains``.

    Each contact: {name, title, linkedin_url, company, domain, person_id}.
    A failure for one company is logged and skipped — never crashes the stage.
    """
    api_key = get_key("PROSPEO_API_KEY")
    headers = {
        "X-KEY": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    contacts = []
    for domain in domains:
        log("Prospeo", f"Searching decision makers at {domain}...")
        kept_for_domain = []
        for page in range(1, MAX_PAGES_PER_COMPANY + 1):
            if len(kept_for_domain) >= MAX_CONTACTS_PER_COMPANY:
                break
            body = {
                "page": page,
                "filters": {
                    "company": {"websites": {"include": [domain]}},
                    "person_seniority": {"include": DECISION_MAKER_SENIORITY},
                },
            }
            payload = safe_request(
                "POST",
                PROSPEO_SEARCH_PERSON_URL,
                stage="Prospeo",
                headers=headers,
                json=body,
            )
            rate_limit()

            if payload is None or payload.get("error"):
                log("Prospeo", f"Search failed for {domain} (page {page}).")
                break

            results = payload.get("results") or []
            if not results:
                if page == 1:
                    log("Prospeo", f"No decision makers found for {domain}.")
                break

            for result in results:
                contact = _build_contact(result, domain)
                if not contact["name"]:
                    continue
                if _is_excluded_title(contact["title"]):
                    continue
                kept_for_domain.append(contact)
                if len(kept_for_domain) >= MAX_CONTACTS_PER_COMPANY:
                    break

            pagination = payload.get("pagination") or {}
            if pagination.get("current_page", page) >= pagination.get("total_page", page):
                break

        contacts.extend(kept_for_domain)
        log("Prospeo", f"Kept {len(kept_for_domain)} decision maker(s) for {domain}.")

    if not contacts:
        raise RuntimeError("Prospeo returned no decision makers for any company.")

    log("Prospeo", f"Collected {len(contacts)} decision maker(s) total.")
    return contacts
