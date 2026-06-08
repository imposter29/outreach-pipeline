"""Stage 3 — Email finding via Prospeo (Eazyreach replacement).

Eazyreach credits were not provided, so this stage uses Prospeo's
enrich-person endpoint instead, keyed by linkedin_url when available,
otherwise by full name + company domain.

Docs: https://prospeo.io/api-docs/enrich-person
Endpoint: POST https://api.prospeo.io/enrich-person
Auth: header "X-KEY": PROSPEO_API_KEY.

Request body shape (by LinkedIn URL):
    {"data": {"linkedin_url": "..."}, "only_verified_email": true}
Request body shape (by name + domain):
    {"data": {"full_name": "...", "company_website": "domain.com"},
     "only_verified_email": true}
Response shape:
    {"error": false,
     "person": {"email": {"status": "VERIFIED", "revealed": true,
                          "email": "person@company.com"}}}
"""

from utils import RateLimitError, get_key, log, rate_limit, safe_request


def _format_duration(seconds):
    """Human-friendly 'Xh Ym' from a number of seconds."""
    if not seconds or seconds < 0:
        return "a while"
    hours, rem = divmod(int(seconds), 3600)
    minutes = rem // 60
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"

PROSPEO_ENRICH_PERSON_URL = "https://api.prospeo.io/enrich-person"


def _extract_email(payload):
    """Pull a revealed email out of an enrich-person response, or None."""
    if not isinstance(payload, dict) or payload.get("error"):
        return None
    person = payload.get("person")
    if not isinstance(person, dict):
        return None
    email_obj = person.get("email")
    if isinstance(email_obj, dict):
        if email_obj.get("revealed") and email_obj.get("email"):
            return str(email_obj["email"]).strip().lower()
        return None
    # Some responses may return email as a plain string.
    if isinstance(email_obj, str) and "@" in email_obj:
        return email_obj.strip().lower()
    return None


def _enrich_request(headers, data):
    body = {"data": data, "only_verified_email": True}
    payload = safe_request(
        "POST",
        PROSPEO_ENRICH_PERSON_URL,
        stage="Email",
        headers=headers,
        json=body,
    )
    return _extract_email(payload)


def _find_one(contact, headers):
    """Find a single contact's email; return the email string or None."""
    # 1) Prefer the LinkedIn URL — most reliable identifier.
    linkedin = contact.get("linkedin_url")
    if linkedin:
        email = _enrich_request(headers, {"linkedin_url": linkedin})
        if email:
            return email

    # 2) Fall back to full name + company website (domain).
    name = contact.get("name")
    domain = contact.get("domain")
    if name and domain:
        email = _enrich_request(headers, {"full_name": name, "company_website": domain})
        if email:
            return email

    return None


def find_emails(contacts):
    """Add a verified ``email`` to each contact that has one.

    Returns a new list containing only the contacts for which an email was
    found. Contacts without a discoverable email are logged and skipped.
    """
    api_key = get_key("PROSPEO_API_KEY")
    headers = {
        "X-KEY": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    enriched = []
    for index, contact in enumerate(contacts):
        label = contact.get("name") or contact.get("domain") or "contact"
        log("Email", f"Finding email for {label} ({contact.get('domain')})...")
        try:
            email = _find_one(contact, headers)
        except RateLimitError as exc:
            # Daily quota exhausted — stop now and keep what we already found.
            remaining = len(contacts) - index
            log(
                "Email",
                f"Prospeo daily rate limit hit — resets in "
                f"{_format_duration(exc.reset_seconds)}. Stopping email "
                f"finding with {remaining} contact(s) not yet processed.",
            )
            break
        except Exception as exc:  # never let one contact crash the stage
            log("Email", f"Error finding email for {label}: {exc}")
            email = None
        rate_limit()

        if email:
            enriched.append({**contact, "email": email})
            log("Email", f"Found {email} for {label}.")
        else:
            log("Email", f"No email found for {label} — skipping.")

    log("Email", f"{len(enriched)}/{len(contacts)} contact(s) have emails.")
    return enriched
