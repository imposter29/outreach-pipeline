"""Shared helpers for the outreach-autopilot pipeline."""

import os
import time

import requests
from dotenv import load_dotenv

# Load .env once at import time so every stage can read keys via os.getenv().
load_dotenv()

# Seconds to sleep between API calls to respect rate limits.
RATE_LIMIT_DELAY = 1


def get_key(name):
    """Return an API key from the environment or raise a clear error."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f"Missing required environment variable: {name}. "
            f"Add it to your .env file."
        )
    return value.strip()


def rate_limit():
    """Sleep between API calls to stay under provider rate limits."""
    time.sleep(RATE_LIMIT_DELAY)


def log(stage, message):
    """Print a clear, prefixed progress line."""
    print(f"[{stage}] {message}", flush=True)


class RateLimitError(Exception):
    """Raised when a daily/quota rate limit is exhausted (not retryable now).

    Carries ``reset_seconds`` so callers can tell the user when to retry.
    """

    def __init__(self, message, reset_seconds=None):
        super().__init__(message)
        self.reset_seconds = reset_seconds


# Max times to wait-and-retry a transient (per-second / per-minute) 429.
MAX_RATE_LIMIT_RETRIES = 3
# Never block longer than this on a single transient retry.
MAX_BACKOFF_SECONDS = 65


def _int_header(resp, name):
    try:
        return int(resp.headers.get(name, ""))
    except (TypeError, ValueError):
        return None


def _handle_429(resp, stage):
    """Decide what to do with a 429. Returns wait seconds for a transient
    limit, or raises RateLimitError when the daily limit is exhausted.
    """
    daily_left = _int_header(resp, "x-daily-request-left")
    daily_reset = _int_header(resp, "x-daily-reset-seconds")
    if daily_left == 0:
        raise RateLimitError(
            "Daily rate limit exhausted.", reset_seconds=daily_reset
        )

    # Transient per-second / per-minute limit — wait until the window resets.
    second_reset = _int_header(resp, "x-second-reset-seconds")
    minute_reset = _int_header(resp, "x-minute-reset-seconds")
    wait = max(second_reset or 0, minute_reset or 0, 1)
    return min(wait + 1, MAX_BACKOFF_SECONDS)


def safe_request(method, url, *, stage, **kwargs):
    """Perform an HTTP request, returning parsed JSON or None on failure.

    Retries transient (per-second / per-minute) 429s with backoff. Raises
    RateLimitError when a daily limit is exhausted so the caller can stop the
    whole stage cleanly. Any other single failure is logged and returns None
    so the caller can skip that item and keep going.
    """
    for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
        try:
            resp = requests.request(method, url, timeout=30, **kwargs)
        except requests.exceptions.RequestException as exc:
            log(stage, f"Request failed: {exc}")
            return None

        if resp.status_code == 429:
            wait = _handle_429(resp, stage)  # raises on daily exhaustion
            if attempt >= MAX_RATE_LIMIT_RETRIES:
                log(stage, "Rate limited; out of retries for this call.")
                return None
            log(stage, f"Rate limited; retrying in {wait}s...")
            time.sleep(wait)
            continue

        try:
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.HTTPError as exc:
            body = ""
            try:
                body = exc.response.text[:300]
            except Exception:
                pass
            log(stage, f"HTTP error: {exc} {body}")
            return None
        except ValueError:
            log(stage, "Response was not valid JSON.")
            return None

    return None


def first_name_of(full_name):
    """Best-effort first name from a full name, falling back to 'there'."""
    if not full_name:
        return "there"
    parts = str(full_name).strip().split()
    return parts[0] if parts else "there"
