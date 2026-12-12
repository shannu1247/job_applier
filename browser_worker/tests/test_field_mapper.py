"""Which profile value goes into which field: fixed rules, no guessing."""

import pytest

from browser_worker.adapters import GENERIC, GREENHOUSE, LEVER, LINKEDIN, WORKDAY, pick_adapter
from browser_worker.field_mapper import FieldInfo, map_field, pick_option


@pytest.mark.parametrize(
    ("label", "type_", "key"),
    [
        ("First Name *", "text", "first_name"),
        ("Given name", "text", "first_name"),
        ("Last Name", "text", "last_name"),
        ("Surname", "text", "last_name"),
        ("Full name ✱", "text", "full_name"),
        ("Name", "text", "full_name"),
        ("Email address", "text", "email"),
        ("E-mail", "text", "email"),
        ("Phone number", "tel", "phone"),
        ("Mobile", "text", "phone"),
        ("LinkedIn Profile", "text", "linkedin"),
        ("GitHub URL", "url", "github"),
        ("Website", "url", "portfolio"),
        ("Portfolio link", "text", "portfolio"),
        ("Current company", "text", "current_company"),
        ("Current job title", "text", "current_title"),
        ("School", "select", "college"),
        ("University name", "text", "college"),
        ("Discipline", "select", "discipline"),
        ("Field of study", "text", "discipline"),
        ("Degree", "select", "degree"),
        ("Graduation year", "text", "graduation_year"),
        ("Current city", "text", "city"),
        ("Location", "text", "location"),
        ("Resume/CV", "file", "resume"),
    ],
)
def test_profile_fields(label, type_, key):
    assert map_field(FieldInfo(type_, label)).key == key


@pytest.mark.parametrize(
    "label",
    ["Gender", "Race/Ethnicity", "Veteran status", "Disability status", "Pronouns",
     "Date of birth", "Sexual orientation"],
)  # fmt: skip
def test_sensitive_questions_are_never_filled(label):
    m = map_field(FieldInfo("select", label))
    assert m.key is None and m.source == "sensitive"


@pytest.mark.parametrize(
    "label",
    ["Are you legally authorized to work in India?", "Will you require visa sponsorship?",
     "Expected salary (CTC)", "Notice period", "Cover Letter", "How did you hear about us?",
     "Why do you want to work here?", "Anything else?"],
)  # fmt: skip
def test_questions_for_you(label):
    m = map_field(FieldInfo("textarea" if "?" in label else "text", label))
    assert m.key is None and m.source == "needs_you" and m.note


def test_cover_letter_file_and_choices_need_you():
    assert map_field(FieldInfo("file", "Cover Letter")).key is None
    assert map_field(FieldInfo("file", "Transcript")).key is None
    assert map_field(FieldInfo("radio", "Willing to relocate?")).source == "needs_you"
    assert map_field(FieldInfo("checkbox", "I agree to the privacy policy")).source == "needs_you"


def test_names_ids_and_autocomplete():
    assert map_field(FieldInfo("text", "", name="firstName")).key == "first_name"
    assert (
        map_field(FieldInfo("text", "Your answer", autocomplete="family-name")).key == "last_name"
    )
    assert map_field(FieldInfo("text", "", name="name"), LEVER.known_names).key == "full_name"
    assert map_field(FieldInfo("text", "x", name="urls[GitHub]"), LEVER.known_names).key == "github"
    assert map_field(FieldInfo("text", "Q", html_id="first_name"), GREENHOUSE.known_names).key == (
        "first_name"
    )
    assert map_field(FieldInfo("text", "Quantum flux")).key is None


def test_sensitive_beats_site_names():
    assert map_field(FieldInfo("select", "Gender", name="email"), {"email": "email"}).key is None


def test_pick_option():
    opts = ["Select...", "IIT Bombay", "IIIT Nagpur", "Other"]
    assert pick_option(opts, "iiit nagpur") == "IIIT Nagpur"
    assert pick_option(["B.Tech", "M.Tech"], "B.Tech") == "B.Tech"
    assert pick_option(["Bachelor's Degree", "Master's Degree"], "Bachelor") == "Bachelor's Degree"
    assert pick_option(opts, "MIT") is None
    assert pick_option(opts, "") is None


def test_adapters_by_url():
    assert pick_adapter("https://boards.greenhouse.io/nimbus/jobs/123") is GREENHOUSE
    assert pick_adapter("https://job-boards.greenhouse.io/nimbus/jobs/123") is GREENHOUSE
    assert pick_adapter("https://jobs.lever.co/nimbus/abc-123") is LEVER
    assert pick_adapter("https://nimbus.wd5.myworkdayjobs.com/en-US/careers/job/1") is WORKDAY
    assert pick_adapter("https://www.linkedin.com/jobs/view/1") is LINKEDIN
    assert pick_adapter("https://careers.quietco.example/jobs/1") is GENERIC
    assert pick_adapter("https://notgreenhouse.io.evil.example/x") is GENERIC
    assert not WORKDAY.supported and not LINKEDIN.supported


def test_lever_opens_the_apply_page():
    assert LEVER.form_url("https://jobs.lever.co/nimbus/abc-123") == (
        "https://jobs.lever.co/nimbus/abc-123/apply"
    )
    assert LEVER.form_url("https://jobs.lever.co/nimbus/abc-123/apply") == (
        "https://jobs.lever.co/nimbus/abc-123/apply"
    )


def test_success_signals():
    assert GREENHOUSE.is_success("https://boards.greenhouse.io/x/jobs/1/confirmation", "")
    assert LEVER.is_success("https://jobs.lever.co/x/1/thanks", "")
    assert GENERIC.is_success("https://x.example/apply", "Thank you for applying to Quietco!")
    assert GENERIC.is_success("https://x.example/apply", "Your application has been received")
    assert GENERIC.is_success("https://x.example/apply", "Please complete the form") is None
    assert (
        GENERIC.is_success("https://x.example/thank-you-page", "") is None
    )  # URL alone is not proof
