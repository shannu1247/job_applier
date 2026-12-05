import pytest

from app.domain.normalize import (
    job_fingerprint,
    normalize_company,
    normalize_title,
    normalize_url,
)
from app.domain.skills import canonical_skill
from app.domain.status import display_status
from app.models.enums import Outcome, PipelineStatus


@pytest.mark.parametrize(
    "a, b",
    [
        ("Acme Inc.", "ACME"),
        ("Acme Technologies Pvt. Ltd.", "acme technologies"),
        ("Procter & Gamble", "Procter and Gamble"),
        ("Café Labs", "Cafe Labs"),
    ],
)
def test_company_variants_match(a, b):
    assert normalize_company(a) == normalize_company(b)


def test_company_keeps_meaningful_words():
    assert normalize_company("Acme Technologies") != normalize_company("Acme")


def test_title_abbreviations():
    assert normalize_title("Sr. SWE") == normalize_title("Senior Software Engineer")
    assert normalize_title("ML Intern") == "machine learning intern"


def test_url_noise_removed_but_job_ids_kept():
    assert normalize_url("https://www.lever.co/acme/abc/?utm_source=li#top") == "lever.co/acme/abc"
    assert normalize_url("https://acme.com/careers?gh_jid=42&ref=x") == "acme.com/careers?gh_jid=42"
    assert normalize_url("https://acme.com/careers?gh_jid=42") != normalize_url(
        "https://acme.com/careers?gh_jid=43"
    )
    assert normalize_url("") == "" and normalize_url(None) == ""


def test_fingerprint_uses_location_only_without_url():
    a = job_fingerprint("Acme", "Intern", None, "Pune")
    b = job_fingerprint("Acme", "Intern", None, "Bengaluru")
    assert a != b
    c = job_fingerprint("Acme", "Intern", "https://acme.com/j/1", "Pune")
    d = job_fingerprint("Acme", "Intern", "https://acme.com/j/1", "Bengaluru")
    assert c == d


def test_canonical_skill():
    assert canonical_skill("  ReactJS ") == "react"
    assert canonical_skill("K8s") == "kubernetes"
    assert canonical_skill("Rust") == "rust"


def test_display_status_prefers_user_outcome():
    assert display_status(PipelineStatus.EMAIL_SENT, Outcome.PENDING) == "email_sent"
    assert display_status(PipelineStatus.EMAIL_SENT, Outcome.REJECTED) == "rejected"
    assert display_status(PipelineStatus.INTERESTED, None) == "interested"
