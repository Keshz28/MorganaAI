"""Application tools — draft an email application, and send it (gated).

draft_application is read-only: it composes the email and shows it for review.
send_application actually sends with the resume + documents attached — it is
consequential, so it sits behind the Tier 6 confirmation gate (registered in
config.yaml safety.require_confirmation). Approving one send never approves
the next.
"""

from .. import applications, email_out


def tools(config: dict):
    from . import Tool

    def draft_application(to_email: str, role: str, body: str = "") -> str:
        """Compose (but do NOT send) an application email for review."""
        docs = email_out.list_documents(config)
        attach_note = (
            "Attachments: " + ", ".join(p.name for p in docs)
            if docs
            else "Attachments: NONE — put your resume in the documents folder first."
        )
        subject = config["email"].get("subject_template", "Application: {role}").format(role=role)
        default_body = body.strip() or (
            f"Dear Hiring Team,\n\nI'm writing to apply for the {role} position. "
            "Please find my resume and supporting documents attached. I'd welcome "
            "the opportunity to discuss how I can contribute.\n\n"
            "Best regards,\n" + config["email"].get("from_name", "")
        )
        return (
            "DRAFT — not sent. Review, then say 'send it' to approve.\n"
            "----------------------------------------\n"
            f"To:      {to_email}\n"
            f"Subject: {subject}\n"
            f"{attach_note}\n"
            "----------------------------------------\n"
            f"{default_body}"
        )

    def send_application(to_email: str, role: str, body: str = "", company: str = "") -> str:
        """Send the application email with resume + documents attached."""
        docs = email_out.list_documents(config)
        if not docs:
            return (
                "No documents to attach — put your resume in "
                f"{email_out.docs_dir(config)} first, sir."
            )
        subject = config["email"].get("subject_template", "Application: {role}").format(role=role)
        final_body = body.strip() or (
            f"Dear Hiring Team,\n\nI'm writing to apply for the {role} position. "
            "Please find my resume and supporting documents attached. I'd welcome "
            "the opportunity to discuss how I can contribute.\n\n"
            "Best regards,\n" + config["email"].get("from_name", "")
        )
        try:
            email_out.send(config, to_email, subject, final_body, attachments=docs)
        except email_out.EmailError as e:
            return f"Send failed: {e}"
        applications.record(config, to_email, company or to_email, subject)
        return (
            f"Sent, sir — application for '{role}' emailed to {to_email} with "
            f"{len(docs)} document(s) attached. Logged for reply tracking."
        )

    return [
        Tool(
            name="draft_application",
            description=(
                "Compose a job application email and show it for review WITHOUT "
                "sending. Use first whenever the user wants to apply for a job by "
                "email, so they can see and approve the wording. Needs the recipient "
                "email and the role title."
            ),
            schema={"to_email": str, "role": str, "body": str},
            func=draft_application,
        ),
        Tool(
            name="send_application",
            description=(
                "SEND a job application email with the user's resume and documents "
                "attached. Only use after showing a draft and the user explicitly "
                "approves. This sends a real email on their behalf. Provide the "
                "recipient email, the role, optionally the company name and custom body."
            ),
            schema={"to_email": str, "role": str, "body": str, "company": str},
            func=send_application,
            consequential=True,  # Tier 6 gate: never sends without explicit yes
        ),
    ]
