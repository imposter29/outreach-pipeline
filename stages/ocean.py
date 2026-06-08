"""Stage 1 — Ocean.io: find lookalike companies for a seed domain.

Docs: https://docs.ocean.io (operation: searchCompaniesV3)
Endpoint: POST https://api.ocean.io/v3/search/companies
Auth: header "X-API-TOKEN": OCEAN_API_KEY.

Request body shape:
    {"companiesFilters": {"lookalikeDomains": ["seed.com"]}, "size": N}
Response shape:
    {"total": N, "searchAfter": <cursor>, "missingDomains": {...},
     "companies": [{"company": {"domain": "foo.com", ...}, "relevance": "A"}]}
"""

from utils import get_key, log, rate_limit, safe_request

OCEAN_SEARCH_URL = "https://api.ocean.io/v3/search/companies"
MAX_LOOKALIKES = 10
PAGE_SIZE = 10


def _domain_of(item):
    """Extract a normalized domain from a result item ({company:{domain}})."""
    if not isinstance(item, dict):
        return None
    company = item.get("company") if isinstance(item.get("company"), dict) else item
    domain = company.get("domain") or company.get("rootUrl")
    if not domain:
        return None
    domain = str(domain).strip().lower()
    domain = domain.replace("https://", "").replace("http://", "")
    domain = domain.replace("www.", "").strip("/")
    return domain or None


def find_lookalikes(seed_domain, limit=MAX_LOOKALIKES):
    """Return up to ``limit`` lookalike company domains for ``seed_domain``.

    Uses Ocean.io's cursor-based pagination (``searchAfter``). Raises
    RuntimeError if the stage produces nothing so the orchestrator can exit.
    """
    api_key = get_key("OCEAN_API_KEY")
    headers = {
        "X-API-TOKEN": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    domains = []
    seen = {seed_domain.lower()}
    search_after = None
    page = 1

    while len(domains) < limit:
        body = {
            "companiesFilters": {"lookalikeDomains": [seed_domain]},
            "size": PAGE_SIZE,
        }
        if search_after is not None:
            body["searchAfter"] = search_after

        log("Ocean", f"Fetching lookalikes for {seed_domain} (page {page})...")
        payload = safe_request(
            "POST", OCEAN_SEARCH_URL, stage="Ocean", headers=headers, json=body
        )

        if payload is None:
            break

        # Ocean returns missingDomains when the seed can't be crawled.
        missing = payload.get("missingDomains") if isinstance(payload, dict) else None
        if missing and seed_domain.lower() in {d.lower() for d in missing}:
            reason = missing.get(seed_domain) or list(missing.values())[0]
            raise RuntimeError(
                f"Ocean.io could not process seed domain '{seed_domain}': {reason}"
            )

        companies = payload.get("companies") if isinstance(payload, dict) else None
        if not companies:
            log("Ocean", "No more lookalike results.")
            break

        for item in companies:
            domain = _domain_of(item)
            if domain and domain not in seen:
                seen.add(domain)
                domains.append(domain)
                if len(domains) >= limit:
                    break

        # Advance the cursor; stop if exhausted or the page was short.
        search_after = payload.get("searchAfter")
        if not search_after or len(companies) < PAGE_SIZE:
            break

        page += 1
        rate_limit()

    domains = domains[:limit]
    if not domains:
        raise RuntimeError(
            "Ocean.io returned no lookalike companies (check OCEAN_API_KEY "
            "and that the seed domain is a crawlable company site)."
        )

    log("Ocean", f"Found {len(domains)} lookalike companies.")
    return domains
