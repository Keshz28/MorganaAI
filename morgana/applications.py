"""Application tracker + reply monitoring (Stage 4).

Logs every application Morgana sends, and checks the user's Gmail (IMAP) for
replies from the companies applied to, so she can report how things went.

Reply checking needs Gmail credentials (GMAIL_ADDRESS + GMAIL_APP_PASSWORD in
.env). Without them, check_replies quietly returns nothing — the radar and the
rest of Morgana keep working.
"""

import email
import imaplib
import json
import os
from datetime import datetime, timedelta
from email.utils import parseaddr
from pathlib import Path

from .config import PROJECT_ROOT


def _store_path(config: dict) -> Path:
    return PROJECT_ROOT / config["paths"]["data_dir"] / "applications.json"


def load(config: dict) -> list[dict]:
    path = _store_path(config)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(config: dict, items: list[dict]) -> None:
    path = _store_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def record(config: dict, to_email: str, company: str, subject: str) -> dict:
    items = load(config)
    entry = {
        "id": max((a["id"] for a in items), default=0) + 1,
        "to": to_email.lower(),
        "company": company,
        "subject": subject,
        "sent": datetime.now().isoformat(timespec="seconds"),
        "status": "sent",
        "replied": False,
    }
    items.append(entry)
    save(config, items)
    return entry


def check_replies(config: dict) -> list[str]:
    """Look in Gmail for replies from any address we applied to. Returns short
    human-readable strings for anything newly replied; marks them in the store."""
    address = os.environ.get("GMAIL_ADDRESS")
    password = (os.environ.get("GMAIL_APP_PASSWORD") or "").replace(" ", "")
    if not address or not password:
        return []  # email not configured yet — silent, non-fatal
    items = load(config)
    open_apps = [a for a in items if not a["replied"]]
    if not open_apps:
        return []

    from_addrs = {a["to"] for a in open_apps}
    since = (datetime.now() - timedelta(days=30)).strftime("%d-%b-%Y")
    found: list[str] = []
    try:
        imap = imaplib.IMAP4_SSL("imap.gmail.com")
        imap.login(address, password)
        imap.select("INBOX")
        for addr in from_addrs:
            typ, data = imap.search(None, f'(FROM "{addr}" SINCE {since})')
            if typ != "OK" or not data or not data[0]:
                continue
            ids = data[0].split()
            if not ids:
                continue
            # Read the most recent matching message for a subject line.
            typ, msg_data = imap.fetch(ids[-1], "(RFC822.HEADER)")
            subject = ""
            if typ == "OK" and msg_data and msg_data[0]:
                msg = email.message_from_bytes(msg_data[0][1])
                subject = str(msg.get("Subject", ""))[:80]
            for a in open_apps:
                if a["to"] == addr:
                    a["replied"] = True
                    a["status"] = "replied"
                    company = a["company"] or addr
                    found.append(f"{company} replied — “{subject}”" if subject else f"{company} replied")
        imap.logout()
    except (imaplib.IMAP4.error, OSError):
        return []  # transient IMAP issue — try again next beat
    if found:
        save(config, items)
    return found


def tools(config: dict):
    from .tools import Tool

    def application_status() -> str:
        items = load(config)
        if not items:
            return "You haven't sent any applications through me yet, sir."
        lines = []
        for a in items:
            mark = "✓ replied" if a["replied"] else "· awaiting reply"
            lines.append(f"#{a['id']} {a['company'] or a['to']} — {a['sent'][:10]} ({mark})")
        return "\n".join(lines)

    return [
        Tool(
            name="application_status",
            description=(
                "Report on the job applications Morgana has sent for the user — who, "
                "when, and whether the company has replied. Use when they ask how their "
                "applications are going, or which ones they've applied to."
            ),
            schema={},
            func=application_status,
        ),
    ]
