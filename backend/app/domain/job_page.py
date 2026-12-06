"""Read a job post from a link, safely.

Safety rules (the server fetches a URL the user typed):
- only http/https on the normal ports;
- every address the host name resolves to must be public, checked again on
  every redirect, so the app cannot be used to reach localhost, Docker
  services or the home network;
- at most 2 MB, 15 seconds, 4 redirects; HTML or plain text only.
LinkedIn is refused on purpose (its terms forbid automated access; see PLAN R1).

Many career sites (Workday, Greenhouse, Lever, ...) embed a schema.org
`JobPosting` as JSON-LD. When present it is used first, because it is clean
even when the visible page is built by JavaScript.
"""

import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.errors import AppError

MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 4
TIMEOUT = 15.0
MIN_TEXT_CHARS = 200
_USER_AGENT = "Mozilla/5.0 (compatible; JobApplier/0.1; personal job search assistant)"

_BLOCKED_DOMAINS = ("linkedin.com", "lnkd.in")


class PageFetchError(AppError):
    status_code = 422


# ------------------------------------------------------------------ URL safety


def _is_blocked_domain(host: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in _BLOCKED_DOMAINS)


def _resolve(host: str, port: int) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def check_url(url: str) -> None:
    """Raise PageFetchError unless the URL is safe to fetch."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme not in ("http", "https") or not host:
        raise PageFetchError("Only http and https links can be read.")
    if _is_blocked_domain(host):
        raise PageFetchError(
            "LinkedIn pages cannot be read automatically (LinkedIn does not allow it). "
            "Open the post, copy its text and paste it here."
        )
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as e:
        raise PageFetchError("The link has an invalid port.") from e
    if port not in (80, 443):
        raise PageFetchError("Only links on the normal web ports can be read.")
    try:
        addresses = _resolve(host, port)
    except (socket.gaierror, UnicodeError) as e:
        raise PageFetchError("That website could not be found. Check the link.") from e
    for addr in addresses:
        ip = ipaddress.ip_address(addr.split("%")[0])
        if not ip.is_global:
            raise PageFetchError("Links to private or local network addresses are not allowed.")


# ------------------------------------------------------------------ fetching


def fetch_job_page(url: str, client: httpx.Client | None = None) -> str:
    """Return readable job text from a link, or raise PageFetchError with advice."""
    own = client is None
    client = client or httpx.Client(
        timeout=TIMEOUT, follow_redirects=False, headers={"User-Agent": _USER_AGENT}
    )
    try:
        body, content_type = _get(client, url)
    finally:
        if own:
            client.close()

    if "html" in content_type:
        text = html_to_job_text(body)
    else:
        text = re.sub(r"[ \t]+", " ", body).strip()
    if len(text) < MIN_TEXT_CHARS:
        raise PageFetchError(
            "This page builds its content with JavaScript or needs a login, so it could "
            "not be read. Copy the job text and paste it instead."
        )
    return text[:50_000]


def _get(client: httpx.Client, url: str) -> tuple[str, str]:
    for _ in range(MAX_REDIRECTS + 1):
        check_url(url)
        try:
            with client.stream("GET", url) as resp:
                if resp.is_redirect:
                    location = resp.headers.get("location")
                    if not location:
                        raise PageFetchError("The website sent a broken redirect.")
                    url = urljoin(url, location)
                    continue
                if resp.status_code in (401, 403):
                    raise PageFetchError(
                        "The website refused to share this page (it may need a login). "
                        "Paste the job text instead."
                    )
                if resp.status_code == 404:
                    raise PageFetchError("The page was not found. The job may be closed.")
                if resp.status_code >= 400:
                    raise PageFetchError(
                        f"The website answered with error {resp.status_code}. "
                        "Paste the job text instead."
                    )
                content_type = resp.headers.get("content-type", "").lower()
                if not ("html" in content_type or content_type.startswith("text/plain")):
                    raise PageFetchError("The link is not a web page (for example a PDF).")
                chunks: list[bytes] = []
                size = 0
                for chunk in resp.iter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise PageFetchError("The page is too large to read.")
                    chunks.append(chunk)
                encoding = resp.charset_encoding or "utf-8"
                return b"".join(chunks).decode(encoding, errors="replace"), content_type
        except httpx.TimeoutException as e:
            raise PageFetchError("The website took too long to answer.") from e
        except httpx.HTTPError as e:
            raise PageFetchError("The website could not be reached.") from e
    raise PageFetchError("The link redirects too many times.")


# ------------------------------------------------------------------ HTML -> text

_SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe", "head"}
_BLOCK_TAGS = {
    "p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr",
    "section", "article", "header", "footer", "table", "dd", "dt", "blockquote",
}  # fmt: skip
_NOISE_TAGS = {"nav", "footer", "form", "button", "select"}


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.json_ld: list[str] = []
        self._skip = 0
        self._noise = 0
        self._in_json_ld = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script" and ("type", "application/ld+json") in attrs:
            self._in_json_ld = True
            self.json_ld.append("")
            return
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag in _NOISE_TAGS:
            self._noise += 1
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("• ")

    def handle_endtag(self, tag: str) -> None:
        if self._in_json_ld and tag == "script":
            self._in_json_ld = False
            return
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in _NOISE_TAGS:
            self._noise = max(0, self._noise - 1)
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self.json_ld[-1] += data
        elif not self._skip and not self._noise:
            self.parts.append(data)


def _tidy(text: str) -> str:
    lines = (re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.splitlines())
    out: list[str] = []
    for ln in lines:
        if ln in ("", "•"):
            if out and out[-1] != "":
                out.append("")
        else:
            out.append(ln)
    return "\n".join(out).strip()


def html_fragment_to_text(html: str) -> str:
    p = _TextParser()
    p.feed(html)
    p.close()
    return _tidy("".join(p.parts))


def _find_job_posting(node: Any) -> dict[str, Any] | None:
    if isinstance(node, list):
        for item in node:
            if found := _find_job_posting(item):
                return found
    elif isinstance(node, dict):
        kind = node.get("@type")
        if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
            return node
        if "@graph" in node:
            return _find_job_posting(node["@graph"])
    return None


def _job_posting_text(jp: dict[str, Any]) -> str:
    def name_of(v: Any) -> str:
        if isinstance(v, dict):
            return str(v.get("name") or "")
        return str(v) if isinstance(v, str) else ""

    lines: list[str] = []
    if title := name_of(jp.get("title")):
        lines.append(f"Job title: {title}")
    if company := name_of(jp.get("hiringOrganization")):
        lines.append(f"Company: {company}")
    places = jp.get("jobLocation")
    places = places if isinstance(places, list) else [places] if places else []
    locs = []
    for place in places:
        addr = place.get("address") if isinstance(place, dict) else None
        if isinstance(addr, dict):
            bits = [addr.get(k) for k in ("addressLocality", "addressRegion", "addressCountry")]
            locs.append(", ".join(name_of(b) for b in bits if b))
    if locs:
        lines.append("Location: " + "; ".join(sorted(set(filter(None, locs)))))
    if jp.get("jobLocationType") == "TELECOMMUTE":
        lines.append("Work mode: Remote")
    if kind := jp.get("employmentType"):
        lines.append("Employment type: " + (", ".join(kind) if isinstance(kind, list) else kind))
    if desc := jp.get("description"):
        lines.append("")
        lines.append(html_fragment_to_text(str(desc)))
    return "\n".join(lines).strip()


def html_to_job_text(html: str) -> str:
    """Prefer the JobPosting JSON-LD; fall back to the page's visible text."""
    p = _TextParser()
    p.feed(html)
    p.close()
    for raw in p.json_ld:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if (jp := _find_job_posting(data)) and len(text := _job_posting_text(jp)) >= MIN_TEXT_CHARS:
            return text
    return _tidy("".join(p.parts))
