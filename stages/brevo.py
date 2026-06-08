"""Stage 4 — Brevo: send personalized cold outreach emails.

Docs: https://developers.brevo.com
Auth: header "api-key": BREVO_API_KEY.
Endpoint: https://api.brevo.com/v3/smtp/email.
"""

import os

from utils import first_name_of, get_key, log, rate_limit, safe_request

BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"

SENDER_NAME = "Rithwik Kuchana"
SENDER_EMAIL = "rithwik@rithwikkuchana.me"

# Physical mailing address for the unsubscribe footer (required by CAN-SPAM /
# GDPR for cold email). Set SENDER_ADDRESS in .env; the placeholder below is
# NOT legally valid — replace it before sending real outreach.
SENDER_ADDRESS = os.getenv(
    "SENDER_ADDRESS", "[SET SENDER_ADDRESS in .env — street, city, country]"
)

SUBJECT_TEMPLATE = "Quick idea for {company}"

BODY_TEMPLATE = """Hi {first_name},

I came across {company} and was impressed by what you're building.

I'm reaching out because I think there's a strong fit between what we do and the challenges companies like yours face at this stage.

Would you be open to a 15-minute call this week to explore if there's a mutual opportunity?

Looking forward to hearing from you.

Best,
Rithwik Kuchana
rithwik@rithwikkuchana.me"""

# Compliance footer appended to every email.
FOOTER_TEXT = (
    "\n\n---\n"
    "You received this one-time email because your role looked relevant. "
    "If you'd rather not hear from me, reply with \"unsubscribe\" and I'll "
    "remove you immediately.\n"
    "{sender_name}, {sender_address}"
)


def _render(contact):
    first_name = first_name_of(contact.get("name"))
    company = contact.get("company") or contact.get("domain") or "your company"
    subject = SUBJECT_TEMPLATE.format(company=company)
    footer = FOOTER_TEXT.format(
        sender_name=SENDER_NAME, sender_address=SENDER_ADDRESS
    )
    text = BODY_TEMPLATE.format(first_name=first_name, company=company) + footer
    # Simple HTML version: preserve line breaks.
    html = "<p>" + text.replace("\n\n", "</p><p>").replace("\n", "<br>") + "</p>"
    return subject, text, html


def send_emails(contacts):
    """Send a personalized email to each contact. Returns (sent, failed)."""
    api_key = get_key("BREVO_API_KEY")
    headers = {
        "api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    sent = 0
    failed = 0
    for contact in contacts:
        email = contact.get("email")
        if not email:
            log("Brevo", f"Skipping {contact.get('name')} (no email).")
            failed += 1
            continue

        subject, text, html = _render(contact)
        payload = {
            "sender": {"name": SENDER_NAME, "email": SENDER_EMAIL},
            "to": [{"email": email, "name": contact.get("name") or email}],
            "subject": subject,
            "textContent": text,
            "htmlContent": html,
        }

        log("Brevo", f"Sending to {contact.get('name')} <{email}>...")
        result = safe_request(
            "POST",
            BREVO_SEND_URL,
            stage="Brevo",
            headers=headers,
            json=payload,
        )
        rate_limit()

        if result is not None:
            sent += 1
            log("Brevo", f"Sent to {email}.")
        else:
            failed += 1
            log("Brevo", f"Failed to send to {email}.")

    log("Brevo", f"Done. {sent} sent, {failed} failed.")
    if sent == 0 and failed > 0:
        log(
            "Brevo",
            "All sends failed. Most common cause: the sender "
            f"'{SENDER_EMAIL}' is not a verified sender/domain in Brevo. "
            "See the HTTP error body above for Brevo's exact reason.",
        )
    return sent, failed
