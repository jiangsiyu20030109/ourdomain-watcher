#!/usr/bin/env python3
"""
OurDomain Amsterdam South East - apartment availability watcher
================================================================

Checks the OurDomain booking portal and e-mails you the MOMENT one of the
apartments you want becomes available. You only care about:
    • 1 Bedroom (monthly income required)
    • 2 Bedroom (monthly income required)
'Superior' variants and studios are deliberately ignored (see EXCLUDE below).

WHY THE PORTAL AND NOT THE BROCHURE PAGE?
  The public pages (.../1-bedroom-apartment, .../2-bedroom-apartment) are static
  marketing pages - their text does NOT change when a unit frees up. The live
  availability lives in the booking system (securerc.co.uk), so we watch that.

PLEASE BE A GOOD CITIZEN
  - This is a PERSONAL, low-frequency monitor. Every 10-60 min is plenty.
    Do NOT hammer the site every few seconds.
  - Respect OurDomain's terms of service. Treat the site's own "NOTIFY ME"
    waitlist as your PRIMARY alert and this script as a backup.

SETUP
-----
1. Python 3.9+
2. Install dependencies:
       pip install playwright
       playwright install chromium
3. Configure e-mail via environment variables (see watcher_email.env). If you
   skip this, the script just prints alerts to the screen instead.
4. First run = creates a baseline (no e-mail sent).
5. Run it on a schedule (cron) or with --loop on an always-on machine.

DEBUGGING
  python ourdomain_watcher.py --headful --dump --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import smtplib
import sys
import time
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit(
        "Playwright is not installed.\n"
        "Run:  pip install playwright  &&  playwright install chromium"
    )

# --------------------------------------------------------------------------- #
# CONFIG - edit these                                                          #
# --------------------------------------------------------------------------- #

# The floor-plans overview page lists every apartment type with its current
# availability. Both brochure pages' "CHECK AVAILABILITY" buttons point here.
TARGETS = [
    {
        "label": "OurDomain South East - floor plans",
        "url": (
            "https://southeast-thisisourdomain.securerc.co.uk/"
            "onlineleasing/ourdomain-amsterdam-south-east/floorplans.aspx"
        ),
    },
]

# Only these apartment types matter to you (case-insensitive substring match).
WANTED = ["1 bedroom", "2 bedroom"]
# Skip any unit whose name contains one of these -> ignores 'Superior' variants
# (studios don't contain '1/2 bedroom' so they're already excluded).
EXCLUDE = ["superior"]

# Links included in the alert e-mail so you can click straight through.
BOOK_LINKS = {
    "1BR brochure": "https://www.thisisourdomain.nl/amsterdam-south-east-apartments/1-bedroom-apartment",
    "2BR brochure": "https://www.thisisourdomain.nl/amsterdam-south-east-apartments/2-bedroom-apartment",
    "Booking portal": "https://southeast-thisisourdomain.securerc.co.uk/onlineleasing/ourdomain-amsterdam-south-east/floorplans.aspx",
}

STATE_FILE = Path(os.environ.get("WATCHER_STATE", "watcher_state.json"))
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# --------------------------------------------------------------------------- #
# Core logic                                                                  #
# --------------------------------------------------------------------------- #

def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def fetch_text(url: str, headful: bool = False) -> str:
    """Render the page in a real browser and return its visible text."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headful)
        ctx = browser.new_context(user_agent=USER_AGENT, locale="en-GB")
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(8_000)  # let client-side widgets settle
        text = page.inner_text("body")
        browser.close()
    return text


def normalize(text: str) -> list[str]:
    """Collapse whitespace and drop blank lines for stable comparison."""
    out = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if line:
            out.append(line)
    return out


def is_wanted(name: str) -> bool:
    low = name.lower()
    return any(w in low for w in WANTED) and not any(x in low for x in EXCLUDE)


def prettify(name: str) -> str:
    """'2 BEDROOM (MONTHLY INCOME REQUIRED)' -> '2 Bedroom'."""
    name = re.sub(r"\(monthly income required\)", "", name, flags=re.I)
    return name.strip(" -–—").title()


def available_wanted_units(lines: list[str]) -> list[str]:
    """Names of the apartments you want that are currently marked '(Available)'.

    On the live page each bookable unit shows its name on one line followed by an
    '(Available)' badge on the next line. We only keep the ones that pass
    is_wanted (plain 1BR / 2BR, no 'Superior').
    """
    found = []
    for i, line in enumerate(lines):
        if line.lower() == "(available)" and i > 0:
            raw = lines[i - 1]
            if is_wanted(raw):
                name = prettify(raw)
                if name and name not in found:
                    found.append(name)
    return found


def build_body(label: str, url: str, newly: list[str], available: list[str]) -> str:
    links = "\n".join(f"  {name}: {link}" for name, link in BOOK_LINKS.items())
    newly_txt = "\n".join(f"  • {u}" for u in newly)
    return (
        f"Good news - an apartment you're watching is now available at "
        f"OurDomain South East.\n\n"
        f"JUST BECAME AVAILABLE:\n{newly_txt}\n\n"
        f"All your wanted units available right now: {', '.join(available)}\n\n"
        f"Page: {label}\n{url}\n\n"
        f"Apply / check now:\n{links}\n"
    )


def send_email(subject: str, body: str) -> None:
    host = os.environ.get("SMTP_HOST")
    port = int(os.environ.get("SMTP_PORT", "465"))
    user = os.environ.get("SMTP_USER")
    pw = os.environ.get("SMTP_PASS")
    to = os.environ.get("ALERT_TO", user or "")

    if not all([host, user, pw, to]):
        print("[warn] e-mail not configured - printing the alert instead:\n")
        print("SUBJECT:", subject)
        print(body)
        return

    msg = EmailMessage()
    msg["From"] = user
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=30) as s:
            s.login(user, pw)
            s.send_message(msg)
    else:  # e.g. 587 with STARTTLS
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls()
            s.login(user, pw)
            s.send_message(msg)
    print(f"[ok] alert e-mailed to {to}")


def send_push(title: str, message: str, click_url: str) -> None:
    """Send a phone notification via ntfy.sh (free). No-op if NTFY_TOPIC unset."""
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        return
    try:
        req = urllib.request.Request(
            f"https://ntfy.sh/{topic}",
            data=message.encode("utf-8"),
            headers={
                "Title": title,
                "Priority": "urgent",
                "Tags": "house,tada",
                "Click": click_url,
            },
        )
        urllib.request.urlopen(req, timeout=15)
        print("[ok] phone push sent via ntfy")
    except Exception as e:
        print(f"[warn] phone push failed: {e}")


def run_once(headful=False, dump=False, dry_run=False) -> bool:
    state = load_state()
    alerted = False

    for target in TARGETS:
        url, label = target["url"], target["label"]
        try:
            text = fetch_text(url, headful=headful)
        except Exception as e:
            print(f"[error] could not load {label}: {e}")
            continue

        lines = normalize(text)

        if dump:
            print(f"\n----- {label}: rendered text (first 4000 chars) -----")
            print("\n".join(lines)[:4000])
            print("----- end -----\n")

        available = available_wanted_units(lines)
        prev = state.get(url, {})
        prev_available = prev.get("available")
        first_run = prev_available is None

        # Alert only for wanted units that are available now but weren't before.
        newly = [u for u in available if u not in (prev_available or [])]

        if first_run:
            print(f"[init] baseline saved for {label} (no alert on first run). "
                  f"Wanted units available now: {available or 'none'}")
        elif newly:
            subject = f"OurDomain ALERT: {', '.join(newly)} now available!"
            body = build_body(label, url, newly, available)
            if dry_run:
                print("[dry-run] would send:\n" + subject + "\n\n" + body)
            else:
                send_email(subject, body)
                send_push(
                    subject,
                    f"{', '.join(newly)} available now at OurDomain South East. "
                    f"Tap to open the booking page.",
                    BOOK_LINKS["Booking portal"],
                )
            alerted = True
        else:
            print(f"[ok] no new 1BR/2BR for {label}. "
                  f"(available now: {available or 'none'})")

        now_iso = datetime.now(timezone.utc).isoformat()
        entry = {
            "available": available,
            "checked": now_iso,
            # Remember the last time a wanted unit was actually up (carried
            # forward across checks; refreshed whenever something is available).
            "last_available_at": prev.get("last_available_at"),
            "last_available_units": prev.get("last_available_units"),
        }
        if available:
            entry["last_available_at"] = now_iso
            entry["last_available_units"] = available
        state[url] = entry

    save_state(state)
    return alerted


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Watch OurDomain Amsterdam South East for 1BR/2BR availability."
    )
    ap.add_argument("--loop", action="store_true",
                    help="keep running and re-check on an interval")
    ap.add_argument("--interval", type=float, default=45,
                    help="minutes between checks in --loop mode (default 45)")
    ap.add_argument("--headful", action="store_true",
                    help="show the browser window (debugging)")
    ap.add_argument("--dump", action="store_true",
                    help="print the page text the script sees, then continue")
    ap.add_argument("--dry-run", action="store_true",
                    help="never send e-mail, just print what it would send")
    args = ap.parse_args()

    if not args.loop:
        run_once(args.headful, args.dump, args.dry_run)
        return

    print(f"Loop mode: checking every ~{args.interval} min. Ctrl-C to stop.")
    while True:
        try:
            run_once(args.headful, args.dump, args.dry_run)
        except Exception as e:
            print(f"[error] run failed: {e}")
        time.sleep(args.interval * 60 + random.uniform(0, 60))  # + jitter


if __name__ == "__main__":
    main()


# --------------------------------------------------------------------------- #
# SCHEDULING (pick one)                                                        #
# --------------------------------------------------------------------------- #
#
# macOS / Linux (cron) - every 10 min via the run_watcher.sh wrapper:
#   */10 * * * * /bin/bash "/path/to/run_watcher.sh"
#
# Windows (Task Scheduler): Basic Task -> repeat every N min -> Start a program
#   python.exe with argument ourdomain_watcher.py, "Start in" = this folder.
