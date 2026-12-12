"""Build the RFC 2822 message that Gmail sends: plain text + optional PDF attachment.

Plain text only (no HTML, no tracking pixels): it reads as a personal email.
Header injection is impossible here: addresses and the subject are checked for line
breaks, and the `email` package folds and encodes everything else.
"""

import re
import secrets
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate

_LINE_BREAK = re.compile(r"[\r\n]")


class MimeError(ValueError):
    pass


def new_message_id(domain: str) -> str:
    """Our own Message-ID, saved before sending so follow-ups can thread (PLAN R6)."""
    return f"<ja.{secrets.token_hex(12)}@{domain}>"


def _address(addr: str, name: str | None = None) -> Address:
    if _LINE_BREAK.search(addr) or (name and _LINE_BREAK.search(name)):
        raise MimeError("Line breaks are not allowed in an address")
    if addr.count("@") != 1:
        raise MimeError("Invalid email address")
    user, domain = addr.split("@")
    return Address(display_name=name or "", username=user, domain=domain)


def build_message(
    *,
    to: str,
    subject: str,
    text: str,
    message_id: str,
    sender: str | None = None,
    sender_name: str | None = None,
    attachment: tuple[str, bytes] | None = None,
    in_reply_to: str | None = None,
    references: list[str] | None = None,
) -> bytes:
    if _LINE_BREAK.search(subject):
        raise MimeError("Line breaks are not allowed in the subject")
    msg = EmailMessage()
    msg["To"] = _address(to)
    if sender:  # Gmail fills From with the connected account when it is missing
        msg["From"] = _address(sender, sender_name)
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = message_id
    # Follow-ups: reply headers so mail apps show them in the same conversation.
    refs = [r for r in (references or []) if r and not _LINE_BREAK.search(r)]
    if in_reply_to:
        if _LINE_BREAK.search(in_reply_to):
            raise MimeError("Line breaks are not allowed in In-Reply-To")
        msg["In-Reply-To"] = in_reply_to
    if refs:
        msg["References"] = " ".join(refs)
    msg.set_content(text.replace("\r\n", "\n"), subtype="plain", charset="utf-8")
    if attachment is not None:
        filename, data = attachment
        safe = re.sub(r"[\r\n\"\\/]", "_", filename).strip() or "resume.pdf"
        if not safe.lower().endswith(".pdf"):
            safe += ".pdf"
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=safe)
    return msg.as_bytes()


def full_text(message: str, signature: str) -> str:
    """What the recruiter reads: the checked message, then the signature block."""
    sig = signature.strip()
    return f"{message.strip()}\n\n{sig}\n" if sig else f"{message.strip()}\n"
