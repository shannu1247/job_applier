"""Structured JSON logging with redaction.

Rule from the spec: never log passwords, OAuth tokens or personal data.
`RedactingFilter` masks secrets in both the message text and any `extra=`
fields before a record is written. It is a safety net, not a licence to log
sensitive values on purpose.
"""

import logging
import re
import sys
from typing import Any

from pythonjsonlogger.json import JsonFormatter

REDACTED = "[REDACTED]"

# Keys whose values are always hidden, whatever they contain.
SENSITIVE_KEYS = {
    "password",
    "passwd",
    "secret",
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "authorization",
    "api_key",
    "cookie",
    "set-cookie",
    "client_secret",
    "code",
}

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Bearer / Authorization headers
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/]+=*"), f"Bearer {REDACTED}"),
    # Google OAuth access tokens and refresh tokens
    (re.compile(r"\bya29\.[A-Za-z0-9\-_]+"), REDACTED),
    (re.compile(r"\b1//[A-Za-z0-9\-_]{20,}"), REDACTED),
    # Groq API keys
    (re.compile(r"\bgsk_[A-Za-z0-9]{20,}"), REDACTED),
    # JWTs
    (re.compile(r"\beyJ[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+"), REDACTED),
    # key=value / "key": "value" pairs for sensitive keys
    (
        re.compile(
            r"(?i)\b(password|secret|token|api_key|client_secret)(\"?\s*[:=]\s*\"?)([^\s\",}]+)"
        ),
        rf"\1\2{REDACTED}",
    ),
    # Email addresses
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
    # Phone numbers (7+ digits, optional + and separators)
    (re.compile(r"(?<![\w./-])\+?\d[\d\s\-()]{8,}\d(?![\w./-])"), "[PHONE]"),
]

# Attributes every LogRecord has; anything else came from `extra=`.
_STANDARD_ATTRS = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {
    "message",
    "asctime",
    "taskName",
}


def redact_text(text: str) -> str:
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


def redact_value(key: str, value: Any) -> Any:
    if key.lower() in SENSITIVE_KEYS:
        return REDACTED
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {k: redact_value(str(k), v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact_value(key, v) for v in value]
    return value


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # Freeze the formatted message, then redact it.
        record.msg = redact_text(record.getMessage())
        record.args = None
        for key, value in list(vars(record).items()):
            if key not in _STANDARD_ATTRS:
                setattr(record, key, redact_value(key, value))
        return True


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        JsonFormatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s",
            rename_fields={"asctime": "ts", "levelname": "level", "name": "logger"},
        )
    )
    handler.addFilter(RedactingFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    # Uvicorn installs its own handlers; route them through ours.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
