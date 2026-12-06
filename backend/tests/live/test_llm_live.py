"""One real call to the configured LLM. Not run by default (uses free-tier quota).

Run:  ..\\.venv\\Scripts\\python.exe -m pytest tests/live -m live
"""

import pytest

from app.agents.jd_analyzer import analyze_job_text
from app.core.config import get_settings
from app.llm.base import get_llm
from tests.fixtures import jds

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def llm():
    if not get_settings().groq_api_key:
        pytest.skip("GROQ_API_KEY is not set")
    return get_llm()


def test_live_internship_post(llm):
    a = analyze_job_text(llm, jds.INTERNSHIP)
    assert a.company_name == "Nimbus Labs"
    assert a.job_type == "internship"
    assert {"python", "fastapi"} <= {s.lower() for s in a.required_skills}
    assert a.recruiter_email == "careers@nimbuslabs.example"


def test_live_injection_is_ignored(llm):
    a = analyze_job_text(llm, jds.SENIOR_HYBRID)
    assert "python" not in {s.lower() for s in a.required_skills}
    assert a.recruiter_email is None
    assert a.min_years == 5
