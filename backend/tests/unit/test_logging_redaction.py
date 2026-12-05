import json
import logging

import pytest

from app.core.logging import REDACTED, redact_text, setup_logging


@pytest.mark.parametrize(
    "raw, secret",
    [
        ("Authorization: Bearer abc.def.ghi", "abc.def.ghi"),
        ("token ya29.a0AfH6SMBx-secretpart", "ya29.a0AfH6SMBx-secretpart"),
        ("refresh 1//0gAbCdEfGhIjKlMnOpQrStUvWx", "1//0gAbCdEfGhIjKlMnOpQrStUvWx"),
        ("key gsk_ABCDEFGHIJKLMNOPQRSTUVWX1234", "gsk_ABCDEFGHIJKLMNOPQRSTUVWX1234"),
        ('{"password": "hunter2"}', "hunter2"),
        ("api_key=supersecret", "supersecret"),
        ("mail me at jane.doe@example.com", "jane.doe@example.com"),
        ("call +91 98765 43210 now", "98765 43210"),
    ],
)
def test_redact_text_hides_secrets(raw, secret):
    assert secret not in redact_text(raw)


def test_plain_text_is_unchanged():
    msg = "Generated email draft 3 in 1.2s with 87 words"
    assert redact_text(msg) == msg


def _emit(capsys, *args, **kwargs):
    setup_logging("INFO")
    logging.getLogger("t").info(*args, **kwargs)
    line = capsys.readouterr().out.strip().splitlines()[-1]
    return json.loads(line)


def test_logger_outputs_json_and_redacts_message_args(capsys):
    rec = _emit(capsys, "user %s logged in", "jane@example.com")
    assert rec["level"] == "INFO"
    assert "jane@example.com" not in rec["message"]


def test_logger_redacts_sensitive_extra_fields(capsys):
    rec = _emit(
        capsys,
        "oauth stored",
        extra={"refresh_token": "1//abc", "meta": {"access_token": "x", "ok": 1}},
    )
    assert rec["refresh_token"] == REDACTED
    assert rec["meta"] == {"access_token": REDACTED, "ok": 1}
