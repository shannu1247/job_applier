"""AI-written answers to open questions on application forms ("Message / additional notes").

Only free-text questions the app could not fill; never personal or factual ones. The
answer is a suggestion: nothing is typed into the page and nothing is submitted.
"""

import pytest

from app.agents.form_answer import writable
from app.llm.base import LLMResult, get_llm
from tests.db.test_automation import A, fake, field  # noqa: F401 (fixture)
from tests.db.test_emails_api import me  # noqa: F401 (fixture)
from tests.db.test_matching import analyzed_job

ANSWER = (
    "I am a B.Tech Computer Science student at IIIT Nagpur. I have built a Billing API with "
    "FastAPI and PostgreSQL, which matches the backend work in this role. I would welcome "
    "the chance to talk about the Backend Intern position at Nimbus Labs."
)


class AnswerLLM:
    name = "fake"
    model = "fake-model"

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = 0
        self.users: list[str] = []

    def complete_structured(self, *, system, user, schema, prompt_version):
        self.calls += 1
        self.users.append(user)
        answer = self.answers[min(self.calls, len(self.answers)) - 1]
        value = schema.model_validate({"answer": answer, "reason": "ok"})
        return LLMResult(value, self.model, 10, 10, 5, 1)


@pytest.fixture
def use_llm(app):
    def use(*answers):
        llm = AnswerLLM(answers)
        app.dependency_overrides[get_llm] = lambda: llm
        return llm

    return use


def notes_field(**over):
    f = field("f9", "Message / additional notes", required=False, filled=False,
              source="needs_you")  # fmt: skip
    f["type"] = "textarea"
    return {**f, **over}


@pytest.fixture
def run(client, me, fake):  # noqa: F811
    job = analyzed_job(client)
    fake.fields = [
        field("f1", "First name", "Ada"),
        notes_field(),
        field("f3", "Expected salary", required=False, filled=False, source="needs_you"),
    ]
    r = client.post(
        f"{A}/runs", json={"job_id": job["id"], "url": "https://boards.greenhouse.io/x/jobs/1"}
    )
    assert r.status_code == 201, r.text
    return r.json()


def answer(client, run, field_id="f9"):
    return client.post(f"{A}/runs/{run['id']}/answer", json={"field_id": field_id})


@pytest.mark.parametrize(
    ("over", "ok"),
    [
        ({}, True),
        ({"type": "text", "label": "Why do you want to work here?"}, True),
        ({"label": "Expected salary"}, False),
        ({"label": "Notice period"}, False),
        ({"label": "Will you need visa sponsorship?"}, False),
        ({"label": "How did you hear about us?"}, False),
        ({"label": "Gender"}, False),
        ({"type": "select", "options": ["Yes", "No"]}, False),
        ({"source": "profile"}, False),
        ({"source": "sensitive"}, False),
        ({"source": "you"}, True),
    ],
)
def test_which_questions_ai_may_write(over, ok):
    assert writable(notes_field(**over)) is ok


def test_run_marks_writable_fields(run):
    flags = {f["id"]: f["ai_writable"] for f in run["fields"]}
    assert flags == {"f1": False, "f9": True, "f3": False}


def test_answer_is_written_from_facts_and_not_typed_into_page(client, run, use_llm, fake):  # noqa: F811
    llm = use_llm(ANSWER)
    r = answer(client, run)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["answer"] == ANSWER and all(c["ok"] for c in out["checks"]), out
    assert "Read it" in out["note"]
    assert llm.calls == 1
    assert "Message / additional notes" in llm.users[0] and "Nimbus Labs" in llm.users[0]
    assert "(paragraph" not in llm.users[0]  # the email's layout plan is not passed on
    assert fake.updates == [] and fake.submits == 0


def test_invented_fact_is_retried_then_flagged(client, run, use_llm):
    bad = ANSWER + " I also interned at Google."
    llm = use_llm(bad, bad)
    out = answer(client, run).json()
    assert llm.calls == 2 and "Google" in llm.users[1]
    assert out["answer"] == bad and out["note"].startswith("Check this carefully")
    assert not next(c for c in out["checks"] if c["key"] == "facts")["ok"]


def test_retry_fixes_the_answer(client, run, use_llm):
    llm = use_llm(ANSWER + " I also interned at Google.", ANSWER)
    out = answer(client, run).json()
    assert llm.calls == 2 and out["answer"] == ANSWER and all(c["ok"] for c in out["checks"])


def test_no_answer_in_the_facts(client, run, use_llm):
    use_llm(None)
    out = answer(client, run).json()
    assert out["answer"] is None and "Write it yourself" in out["note"]


def test_refused_for_factual_question_and_unknown_field(client, run, use_llm):
    llm = use_llm(ANSWER)
    assert answer(client, run, "f3").status_code == 409
    assert answer(client, run, "f1").status_code == 409
    assert answer(client, run, "nope").status_code == 404
    assert llm.calls == 0


def test_only_while_waiting_for_approval(client, run, use_llm):
    use_llm(ANSWER)
    assert client.post(f"{A}/runs/{run['id']}/cancel").status_code == 200
    assert answer(client, run).status_code == 409


def test_other_user_cannot_use_it(other_client, run, use_llm):
    use_llm(ANSWER)
    assert answer(other_client, run).status_code == 404
