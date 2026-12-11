"""The message Gmail sends: headers, plain text, PDF attachment, no header injection."""

import email
from email import policy

import pytest

from app.domain.mime import MimeError, build_message, full_text, new_message_id


def parse(raw: bytes):
    return email.message_from_bytes(raw, policy=policy.default)


def test_plain_text_with_signature_and_pdf():
    raw = build_message(
        to="hr@nimbus.example",
        subject="Backend Intern – FastAPI",
        text=full_text("Hi team,\n\nBody.\n\nThanks,", "Ada Lovelace\n+91 98765 43210"),
        message_id="<ja.abc@gmail.com>",
        sender="ada@gmail.com",
        sender_name="Ada Lovelace",
        attachment=("Ada Resume.pdf", b"%PDF-1.7 fake"),
    )
    m = parse(raw)
    assert m["To"] == "hr@nimbus.example"
    assert m["From"] == "Ada Lovelace <ada@gmail.com>"
    assert m["Subject"] == "Backend Intern – FastAPI"  # non-ASCII survives encoding
    assert m["Message-ID"] == "<ja.abc@gmail.com>"
    assert m["Date"]
    body = m.get_body(("plain",)).get_content()
    assert body == "Hi team,\n\nBody.\n\nThanks,\n\nAda Lovelace\n+91 98765 43210\n"
    assert m.get_body(("html",)) is None  # no HTML, no tracking
    (att,) = list(m.iter_attachments())
    assert att.get_content_type() == "application/pdf"
    assert att.get_filename() == "Ada Resume.pdf"
    assert att.get_content() == b"%PDF-1.7 fake"


def test_without_attachment_or_sender():
    m = parse(build_message(to="a@b.co", subject="Hi", text="Hello", message_id="<x@y>"))
    assert m["From"] is None and not list(m.iter_attachments())


@pytest.mark.parametrize(
    "kw",
    [
        {"to": "a@b.co\r\nBcc: evil@x.co"},
        {"subject": "Hi\nBcc: evil@x.co"},
        {"sender_name": "Ada\r\nBcc: evil@x.co"},
        {"to": "not-an-address"},
    ],
)
def test_header_injection_is_refused(kw):
    args = {"to": "a@b.co", "subject": "Hi", "text": "x", "message_id": "<x@y>",
            "sender": "me@gmail.com", **kw}  # fmt: skip
    with pytest.raises(MimeError):
        build_message(**args)


def test_attachment_name_is_made_safe():
    m = parse(build_message(to="a@b.co", subject="s", text="t", message_id="<x@y>",
                            attachment=('../"evil"\r\n', b"%PDF")))  # fmt: skip
    name = next(m.iter_attachments()).get_filename()
    assert name.endswith(".pdf") and "/" not in name and "\n" not in name


def test_message_id_is_unique_and_uses_the_domain():
    a, b = new_message_id("gmail.com"), new_message_id("gmail.com")
    assert a != b and a.startswith("<ja.") and a.endswith("@gmail.com>")
