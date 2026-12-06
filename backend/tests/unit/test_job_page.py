"""Reading a job post from a link: URL safety, HTML -> text, fetch limits."""

import json

import httpx
import pytest
import respx

from app.domain import job_page
from app.domain.job_page import (
    MAX_BYTES,
    PageFetchError,
    check_url,
    fetch_job_page,
    html_to_job_text,
)

PUBLIC_IP = "93.184.215.14"
LONG = "We are hiring a backend engineer who knows Python and PostgreSQL. " * 5


@pytest.fixture
def dns(monkeypatch):
    """Fake DNS: host -> address. Unknown hosts resolve to a public address."""
    table: dict[str, str] = {}
    monkeypatch.setattr(job_page, "_resolve", lambda host, port: [table.get(host, PUBLIC_IP)])
    return table


@pytest.mark.parametrize(
    "url, message",
    [
        ("https://www.linkedin.com/jobs/view/123", "LinkedIn"),
        ("https://lnkd.in/abc", "LinkedIn"),
        ("ftp://acme.example/job", "http and https"),
        ("https://acme.example:8080/job", "normal web ports"),
    ],
)
def test_refused_urls(url, message, dns):
    with pytest.raises(PageFetchError, match=message):
        check_url(url)


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "10.0.0.5", "192.168.1.10", "169.254.169.254", "::1", "172.18.0.2"]
)
def test_private_addresses_blocked(address, dns):
    dns["internal.example"] = address
    with pytest.raises(PageFetchError, match="private or local"):
        check_url("http://internal.example/job")


def test_public_address_allowed(dns):
    check_url("https://jobs.acme.example/123")


# ------------------------------------------------------------------ HTML -> text


def test_visible_text_without_scripts_or_menus():
    html = f"""<html><head><title>T</title><style>.a{{}}</style></head><body>
      <nav>Home | Careers | Login</nav>
      <h1>Backend Engineer</h1><script>var secret = 1;</script>
      <p>{LONG}</p><ul><li>Python</li><li>PostgreSQL</li></ul>
      <footer>© Acme</footer></body></html>"""
    text = html_to_job_text(html)
    assert text.startswith("Backend Engineer")
    assert "• Python" in text and "• PostgreSQL" in text
    for noise in ("secret", "Login", "© Acme", ".a{"):
        assert noise not in text


def test_job_posting_json_ld_is_preferred():
    ld = {
        "@context": "https://schema.org", "@type": "JobPosting",
        "title": "Platform Engineer", "hiringOrganization": {"name": "Acme Corp"},
        "jobLocation": [{"address": {"addressLocality": "Pune", "addressCountry": "IN"}}],
        "employmentType": "FULL_TIME",
        "description": f"<p>{LONG}</p><ul><li>Go</li></ul>",
    }  # fmt: skip
    html = f"""<html><head><script type="application/ld+json">{json.dumps(ld)}</script>
      </head><body><div id="root">Loading…</div></body></html>"""
    text = html_to_job_text(html)
    assert text.startswith("Job title: Platform Engineer\nCompany: Acme Corp")
    assert "Location: Pune, IN" in text and "Employment type: FULL_TIME" in text
    assert "• Go" in text and "Loading" not in text


def test_json_ld_in_graph_and_broken_json_ld():
    ld = {"@graph": [{"@type": "Organization"},
                     {"@type": ["JobPosting"], "title": "X", "description": LONG}]}  # fmt: skip
    html = ('<script type="application/ld+json">{broken</script>'
            f'<script type="application/ld+json">{json.dumps(ld)}</script>')  # fmt: skip
    assert html_to_job_text(html).startswith("Job title: X")


# ------------------------------------------------------------------ fetching


def page(body: str, ctype: str = "text/html; charset=utf-8", status: int = 200):
    return httpx.Response(status, headers={"content-type": ctype}, content=body.encode())


@respx.mock
def test_fetch_follows_safe_redirects(dns):
    respx.get("https://acme.example/j/1").mock(
        return_value=httpx.Response(301, headers={"location": "/jobs/1"})
    )
    respx.get("https://acme.example/jobs/1").mock(return_value=page(f"<p>{LONG}</p>"))
    assert fetch_job_page("https://acme.example/j/1").startswith("We are hiring")


@respx.mock
def test_redirect_to_private_address_is_blocked(dns):
    dns["metadata.internal"] = "169.254.169.254"
    respx.get("https://acme.example/j/1").mock(
        return_value=httpx.Response(302, headers={"location": "http://metadata.internal/latest"})
    )
    inner = respx.get("http://metadata.internal/latest")
    with pytest.raises(PageFetchError, match="private or local"):
        fetch_job_page("https://acme.example/j/1")
    assert not inner.called


@respx.mock
def test_redirect_loop(dns):
    respx.get("https://acme.example/a").mock(
        return_value=httpx.Response(302, headers={"location": "/a"})
    )
    with pytest.raises(PageFetchError, match="too many"):
        fetch_job_page("https://acme.example/a")


@pytest.mark.parametrize(
    "response, message",
    [
        (page("x", status=404), "not found"),
        (page("x", status=403), "login"),
        (page("x", status=500), "error 500"),
        (page("%PDF-1.7", ctype="application/pdf"), "not a web page"),
        (page("<div id=root></div><script>app()</script>"), "JavaScript"),
        (page("a" * (MAX_BYTES + 10)), "too large"),
    ],
)
@respx.mock
def test_fetch_failures_explain_what_to_do(response, message, dns):
    respx.get("https://acme.example/job").mock(return_value=response)
    with pytest.raises(PageFetchError, match=message):
        fetch_job_page("https://acme.example/job")


@respx.mock
def test_plain_text_page_and_timeout(dns):
    respx.get("https://acme.example/job.txt").mock(return_value=page(LONG, "text/plain"))
    assert fetch_job_page("https://acme.example/job.txt").startswith("We are hiring")
    respx.get("https://acme.example/slow").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(PageFetchError, match="too long"):
        fetch_job_page("https://acme.example/slow")
