"""Deterministic normalization for duplicate detection.

Two jobs are the same opportunity when company + title + (URL, or location if no
URL) normalize to the same values. Different roles at one company stay separate.
"""

import hashlib
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_COMPANY_SUFFIXES = {
    "inc", "incorporated", "llc", "llp", "ltd", "limited", "pvt", "private", "corp",
    "corporation", "co", "company", "plc", "gmbh", "ag", "sa", "bv", "pte",
}  # fmt: skip

_TITLE_ABBREV = {
    "sr": "senior",
    "jr": "junior",
    "swe": "software engineer",
    "sde": "software development engineer",
    "dev": "developer",
    "eng": "engineer",
    "engg": "engineering",
    "mgr": "manager",
    "ml": "machine learning",
    "ai": "ai",
    "fe": "frontend",
    "be": "backend",
    "intern": "intern",
}

# Query parameters that identify the job itself; everything else (utm_*, ref, ...) is noise.
_JOB_ID_PARAMS = {"gh_jid", "jobid", "job_id", "jid", "id", "lever-source", "currentjobid"}


def _basic(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9+#]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_company(name: str) -> str:
    words = _basic(name).split()
    while words and words[-1] in _COMPANY_SUFFIXES:
        words.pop()
    return " ".join(words)


def normalize_title(title: str) -> str:
    words = [_TITLE_ABBREV.get(w, w) for w in _basic(title).split()]
    return " ".join(words)


def normalize_location(location: str | None) -> str:
    return _basic(location) if location else ""


def normalize_url(url: str | None) -> str:
    if not url or not url.strip():
        return ""
    raw = url.strip()
    if "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    host = parts.hostname or ""
    host = host.removeprefix("www.")
    path = re.sub(r"/+$", "", parts.path) or ""
    query = urlencode(
        sorted((k.lower(), v) for k, v in parse_qsl(parts.query) if k.lower() in _JOB_ID_PARAMS)
    )
    # Scheme is dropped: http and https point at the same posting.
    return urlunsplit(("", host, path.lower(), query, "")).lstrip("/")


def job_fingerprint(
    company: str, title: str, url: str | None = None, location: str | None = None
) -> str:
    anchor = normalize_url(url) or "loc:" + normalize_location(location)
    key = "|".join([normalize_company(company), normalize_title(title), anchor])
    return hashlib.sha256(key.encode()).hexdigest()
