# outreach-autopilot

A fully automated cold-outreach pipeline CLI. You give it **one input — a
company domain** — and it runs four stages end to end, finishing by sending
personalized cold emails (after a single confirmation prompt).

## What it does

| Stage | Provider / Endpoint | Action |
|-------|---------------------|--------|
| 1 | **Ocean.io** — `POST /v3/search/companies` | Find up to 10 lookalike companies for the seed domain |
| 2 | **Prospeo** — `POST /search-person` | Find Founder/C-Suite/VP decision makers at each company |
| 3 | **Prospeo** — `POST /enrich-person` | Find verified work emails for those contacts* |
| 4 | **Brevo** — `POST /v3/smtp/email` | Send each contact a personalized cold email |

\* The spec originally called for Eazyreach in Stage 3, but Eazyreach credits
were not provided, so `stages/eazyreach.py` uses Prospeo's `enrich-person`
endpoint instead.

> **Notes on inputs/accounts:**
> - The seed domain must be a crawlable company site. Ocean.io rejects some
>   domains (e.g. `instagram.com` → "robots disallowed"); use a B2B domain
>   like `stripe.com`.
> - Ocean.io auth uses the `X-API-TOKEN` header; Prospeo uses `X-KEY`;
>   Brevo uses `api-key`.
> - For Brevo to actually deliver, the sender address
>   `rithwik@rithwikkuchana.me` must be a **verified sender/domain** in your
>   Brevo account, and the free plan has a daily send cap.

Built-in safety: it deduplicates contacts by email and shows a summary +
`Confirm send? (yes/no)` prompt before anything is sent.

## Setup

1. **Clone / open the project**, then create and activate a virtualenv:

   ```bash
   python3 -m venv venv
   source venv/bin/activate        # Windows: venv\Scripts\activate
   ```

2. **Install dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

3. **Configure API keys** in a `.env` file in the project root:

   ```env
   OCEAN_API_KEY=your_ocean_key
   PROSPEO_API_KEY=your_prospeo_key
   BREVO_API_KEY=your_brevo_key
   # Physical mailing address for the unsubscribe footer (CAN-SPAM / GDPR).
   # Required for real outreach — the default is a non-valid placeholder.
   SENDER_ADDRESS=Your Company, 123 Main St, City, Country
   ```

   **Credit control:** Stage 2 keeps at most `MAX_CONTACTS_PER_COMPANY`
   (default **2**) decision makers per company and filters out support roles
   (assistants, chief of staff, interns). This bounds how many paid Prospeo
   enrichment calls Stage 3 makes. Tune it in `stages/prospeo.py`.

   **Prospeo rate limits (FREE plan):** the `enrich-person` endpoint (Stage 3)
   is capped at **50 requests/day** on the free plan, separate from your
   monthly email credits. If you hit it, Stage 3 prints when the limit resets
   (a few hours) and stops cleanly, keeping any emails already found — it does
   **not** crash. Transient per-second/per-minute limits are retried
   automatically with backoff. Run again after the reset, or upgrade your plan.

   Keys are read with `os.getenv()` — they are never hardcoded. `.env` is
   git-ignored.

## How to run

```bash
python main.py stripe.com
```

or run it without arguments and it will prompt you:

```bash
python main.py
# Enter seed company domain (e.g. stripe.com): stripe.com
```

The whole pipeline runs from that single command.

## Example output

```
[Main] Starting outreach-autopilot for seed domain: stripe.com

--- Stage 1/4: Ocean.io (lookalike companies) ---
[Ocean] Fetching lookalikes for stripe.com (page 1)...
[Ocean] Found 10 lookalike companies.

--- Stage 2/4: Prospeo (decision makers) ---
[Prospeo] Searching decision makers at adyen.com...
[Prospeo] 2 decision maker(s) at adyen.com.
...
[Prospeo] Collected 14 decision maker(s) total.

--- Stage 3/4: Prospeo (email finding) ---
[Email] Finding email for Jane Doe (adyen.com)...
[Email] Found jane.doe@adyen.com for Jane Doe.
...
[Email] 9/14 contact(s) have emails.
[Main] 9 unique contact(s) ready for outreach.

--- Stage 4/4: Brevo (send outreach emails) ---
============================================================
About to send 9 emails to these contacts:
  - Jane Doe @ Adyen <jane.doe@adyen.com>
  - John Smith @ Checkout.com <john.smith@checkout.com>
  ...
============================================================
Confirm send? (yes/no): yes
[Brevo] Sending to Jane Doe <jane.doe@adyen.com>...
[Brevo] Sent to jane.doe@adyen.com.
...
[Brevo] Done. 9 sent, 0 failed.
[Main] Pipeline complete: 9 email(s) sent, 0 failed.
```

## Error handling

- A single failing contact is skipped, never crashes the run.
- A whole failing stage prints the error and exits gracefully.
- `time.sleep(1)` between API calls respects provider rate limits.
- Contacts are deduplicated by email before sending.

## Project structure

```
outreach-pipeline/
├── main.py            # pipeline orchestration
├── utils.py           # shared helpers (env, logging, HTTP, rate limiting)
├── .env               # API keys (git-ignored, not committed)
├── .gitignore
├── requirements.txt
├── README.md
└── stages/
    ├── __init__.py
    ├── ocean.py       # Stage 1 — lookalike companies
    ├── prospeo.py     # Stage 2 — decision makers
    ├── eazyreach.py   # Stage 3 — email finding (via Prospeo)
    └── brevo.py       # Stage 4 — send emails
```
