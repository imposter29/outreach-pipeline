"""outreach-autopilot — a fully automated cold-outreach pipeline.

One input (a seed company domain), four automated stages:
  1. Ocean.io      -> find lookalike companies
  2. Prospeo       -> find C-suite / VP decision makers
  3. Prospeo email -> find verified work emails (Eazyreach replacement)
  4. Brevo         -> send personalized cold outreach emails

Run:  python main.py [seed_domain]
"""

import sys

from stages import brevo, eazyreach, ocean, prospeo
from utils import log


def get_seed_domain():
    """Read the seed domain from argv or prompt for it."""
    if len(sys.argv) > 1:
        domain = sys.argv[1].strip()
    else:
        domain = input("Enter seed company domain (e.g. stripe.com): ").strip()

    # Normalize away scheme / www / trailing slash.
    domain = domain.replace("https://", "").replace("http://", "")
    domain = domain.replace("www.", "").strip("/").lower()
    return domain


def dedupe_contacts(contacts):
    """Remove duplicate people before the paid enrichment stage.

    Keys on linkedin_url when present, else on (name, domain), so we never
    pay to enrich the same person twice.
    """
    seen = set()
    unique = []
    for contact in contacts:
        linkedin = (contact.get("linkedin_url") or "").strip().lower()
        if linkedin:
            key = ("li", linkedin)
        else:
            key = (
                "nd",
                (contact.get("name") or "").strip().lower(),
                (contact.get("domain") or "").strip().lower(),
            )
        if key in seen:
            continue
        seen.add(key)
        unique.append(contact)
    return unique


def dedupe_by_email(contacts):
    """Remove duplicate contacts that share the same email address."""
    seen = set()
    unique = []
    for contact in contacts:
        email = (contact.get("email") or "").lower()
        if not email or email in seen:
            continue
        seen.add(email)
        unique.append(contact)
    return unique


def confirm_and_send(contacts):
    """Show a summary, ask for confirmation, and send only on 'yes'."""
    print()
    print("=" * 60)
    print(f"About to send {len(contacts)} emails to these contacts:")
    for contact in contacts:
        name = contact.get("name") or "(unknown)"
        company = contact.get("company") or contact.get("domain") or ""
        email = contact.get("email") or ""
        print(f"  - {name} @ {company} <{email}>")
    print("=" * 60)

    answer = input("Confirm send? (yes/no): ").strip().lower()
    if answer != "yes":
        log("Main", "Send cancelled by user. No emails were sent.")
        return

    sent, failed = brevo.send_emails(contacts)
    log("Main", f"Pipeline complete: {sent} email(s) sent, {failed} failed.")


def run():
    seed_domain = get_seed_domain()
    if not seed_domain:
        log("Main", "No seed domain provided. Exiting.")
        sys.exit(1)

    log("Main", f"Starting outreach-autopilot for seed domain: {seed_domain}")

    # --- Stage 1: Ocean.io lookalikes ---
    print("\n--- Stage 1/4: Ocean.io (lookalike companies) ---")
    try:
        domains = ocean.find_lookalikes(seed_domain)
    except Exception as exc:
        log("Main", f"Stage 1 (Ocean) failed: {exc}")
        sys.exit(1)

    # --- Stage 2: Prospeo decision makers ---
    print("\n--- Stage 2/4: Prospeo (decision makers) ---")
    try:
        contacts = prospeo.find_decision_makers(domains)
    except Exception as exc:
        log("Main", f"Stage 2 (Prospeo) failed: {exc}")
        sys.exit(1)

    # Dedupe people BEFORE enrichment so we never pay to enrich a duplicate.
    before = len(contacts)
    contacts = dedupe_contacts(contacts)
    if len(contacts) < before:
        log("Main", f"Deduped {before - len(contacts)} duplicate contact(s).")

    # --- Stage 3: Prospeo email finder ---
    print("\n--- Stage 3/4: Prospeo (email finding) ---")
    try:
        contacts = eazyreach.find_emails(contacts)
    except Exception as exc:
        log("Main", f"Stage 3 (Email) failed: {exc}")
        sys.exit(1)

    contacts = dedupe_by_email(contacts)
    if not contacts:
        log("Main", "No contacts with verified emails. Nothing to send. Exiting.")
        sys.exit(0)
    log("Main", f"{len(contacts)} unique contact(s) ready for outreach.")

    # --- Stage 4: Brevo send (with confirmation) ---
    print("\n--- Stage 4/4: Brevo (send outreach emails) ---")
    try:
        confirm_and_send(contacts)
    except Exception as exc:
        log("Main", f"Stage 4 (Brevo) failed: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print("\nInterrupted. Exiting.")
        sys.exit(130)
