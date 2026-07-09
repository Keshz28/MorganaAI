"""Outbound email — send a job application on the user's behalf, via Gmail SMTP.

Uses a Gmail App Password (GMAIL_ADDRESS + GMAIL_APP_PASSWORD in .env) — the
simplest safe way to let a program send as you, with no Google Cloud project.

Sending is a CONSEQUENTIAL action: the tool that calls send() is behind the
Tier 6 confirmation gate, so a real email never leaves without the user's yes.
"""

import mimetypes
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

from .config import PROJECT_ROOT


class EmailError(Exception):
    """A send failure with a message safe to show the user."""


def docs_dir(config: dict) -> Path:
    raw = Path(config["email"]["documents_dir"])
    return raw if raw.is_absolute() else PROJECT_ROOT / raw


# Never attach these to an application — placeholders, notes-to-self, hidden
# or system files. Only real documents (resume, cover letter, portfolio) go out.
_SKIP_NAMES = {"readme", "readme.txt", "readme.md", "notes.txt", ".gitkeep", "desktop.ini", "thumbs.db"}


def list_documents(config: dict) -> list[Path]:
    d = docs_dir(config)
    if not d.exists():
        return []
    out = []
    for p in sorted(d.iterdir()):
        if not p.is_file():
            continue
        if p.name.startswith(".") or p.name.lower() in _SKIP_NAMES:
            continue
        if p.name.lower().startswith("readme"):
            continue
        out.append(p)
    return out


def send(config: dict, to_email: str, subject: str, body: str,
         attachments: list[Path] | None = None) -> None:
    address = os.environ.get("GMAIL_ADDRESS")
    # Google displays the app password in four space-separated groups for
    # readability; the actual secret is the 16 characters without spaces.
    password = (os.environ.get("GMAIL_APP_PASSWORD") or "").replace(" ", "")
    if not address or not password:
        raise EmailError(
            "Email isn't set up yet — add GMAIL_ADDRESS and GMAIL_APP_PASSWORD to .env."
        )
    msg = EmailMessage()
    msg["From"] = f"{config['email'].get('from_name', '')} <{address}>".strip()
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    for path in attachments or []:
        if not path.is_file():
            continue
        ctype, _ = mimetypes.guess_type(path.name)
        maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
        msg.add_attachment(
            path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name
        )

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
            smtp.login(address, password)
            smtp.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        raise EmailError(
            "Gmail rejected the login. Check GMAIL_APP_PASSWORD is a valid App "
            "Password (not your normal password)."
        ) from e
    except (smtplib.SMTPException, OSError) as e:
        raise EmailError(f"Couldn't send the email: {e}") from e
