"""The browser helper on local copies of job forms (headless Chromium, no real sites).

Checks: fill without submitting, sources per field, never fill sensitive questions,
stop on CAPTCHA / login, submit only after approval and only once, success signals.
"""

import base64
import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from browser_worker import sessions as sessions_mod
from browser_worker.adapters import GENERIC, GREENHOUSE, LEVER
from browser_worker.config import Settings
from browser_worker.server import create_app
from browser_worker.sessions import SessionError, SessionManager

FORMS = Path(__file__).parent / "forms"
PDF = b"%PDF-1.4 test resume"
PROFILE = {
    "first_name": "Ada", "last_name": "Lovelace", "full_name": "Ada Lovelace",
    "email": "ada@example.com", "phone": "+91 98765 43210",
    "linkedin": "https://linkedin.com/in/ada", "github": "https://github.com/ada",
    "portfolio": "https://ada.dev", "college": "IIIT Nagpur", "city": "Pune",
    "location": "Pune, India", "current_company": None,
}  # fmt: skip
RESUME = {"filename": "Ada Resume.pdf", "content_b64": base64.b64encode(PDF).decode()}


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):  # keep test output clean
        pass


@pytest.fixture(scope="module")
def site():
    handler = functools.partial(_Quiet, directory=str(FORMS))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
async def manager(tmp_path):
    m = SessionManager(Settings(token="t" * 40, headless=True, profile_dir=tmp_path / "profile",
                                allow_local=True))  # fmt: skip
    yield m
    await m.shutdown()


@pytest.fixture
def as_adapter(monkeypatch):
    def use(adapter):
        monkeypatch.setattr(sessions_mod, "pick_adapter", lambda url: adapter)

    return use


def by_label(state: dict) -> dict[str, dict]:
    return {f["label"].replace(" *", "").replace(" ✱", ""): f for f in state["fields"]}


async def test_greenhouse_form_is_filled_but_not_submitted(manager, site, as_adapter):
    as_adapter(GREENHOUSE)
    st = await manager.start(f"{site}/greenhouse.html", PROFILE, RESUME)
    assert st["status"] == "awaiting_approval" and st["adapter"] == "greenhouse"
    assert base64.b64decode(st["screenshot_b64"]).startswith(b"\x89PNG")
    f = by_label(st)
    assert (f["First Name"]["value"], f["First Name"]["source"], f["First Name"]["filled"]) == (
        "Ada", "profile", True)  # fmt: skip
    assert f["Email"]["value"] == "ada@example.com" and f["Phone"]["filled"]
    assert f["Resume/CV"]["source"] == "resume" and f["Resume/CV"]["filled"]
    assert f["LinkedIn Profile"]["value"] == "https://linkedin.com/in/ada"
    assert f["School"]["value"] == "IIIT Nagpur" and f["School"]["filled"]
    # Never guessed:
    assert f["Gender"]["source"] == "sensitive" and not f["Gender"]["filled"]
    assert f["Are you legally authorized to work in India?"]["source"] == "needs_you"
    assert f["Why do you want to work at Nimbus Labs?"]["source"] == "needs_you"
    assert f["Cover Letter"]["source"] == "needs_you"
    assert "2 required field(s) still need you" in st["message"]
    # Hidden honeypots and hidden inputs are not offered.
    assert not any(x["name"] in ("website_hp", "token") for x in st["fields"])

    page = manager._session.page
    assert page.url.endswith("/greenhouse.html")  # still on the form: nothing submitted
    assert await page.input_value("#first_name") == "Ada"
    assert await page.eval_on_selector("#resume", "el => el.files[0].name") == "Ada Resume.pdf"
    assert await page.input_value("#gender") == ""


async def test_submit_after_your_answers_is_confirmed_by_the_site(manager, site, as_adapter):
    as_adapter(GREENHOUSE)
    st = await manager.start(f"{site}/greenhouse.html", PROFILE, RESUME)
    f = by_label(st)
    st = await manager.update(st["session_id"], {
        f["Why do you want to work at Nimbus Labs?"]["id"]: "I like your backend work.",
        f["Are you legally authorized to work in India?"]["id"]: "Yes",
    })  # fmt: skip
    f = by_label(st)
    assert f["Are you legally authorized to work in India?"]["source"] == "you"
    assert f["Are you legally authorized to work in India?"]["filled"]
    out = await manager.submit(st["session_id"])
    assert out["result"] == "submitted" and out["status"] == "submitted"
    assert "Confirmation page" in out["evidence"]
    with pytest.raises(SessionError) as e:  # never twice
        await manager.submit(st["session_id"])
    assert e.value.status == 409


async def test_missing_required_answers_fail_with_the_sites_messages(manager, site, as_adapter):
    as_adapter(GREENHOUSE)
    st = await manager.start(f"{site}/greenhouse.html", PROFILE, RESUME)
    out = await manager.submit(st["session_id"])
    assert out["result"] == "failed"
    assert any("Why do you want to work at Nimbus Labs?" in e for e in out["errors"])


async def test_lever_form(manager, site, as_adapter):
    as_adapter(LEVER)
    st = await manager.start(f"{site}/lever/apply.html", PROFILE, RESUME)
    f = by_label(st)
    assert f["Full name"]["value"] == "Ada Lovelace" and f["Full name"]["filled"]
    assert f["GitHub URL"]["value"] == "https://github.com/ada"
    assert f["Current company"]["source"] == "needs_you"  # empty in the profile
    relocate = f["Are you willing to relocate to Pune?"]
    assert relocate["type"] == "radio" and relocate["options"] == ["Yes", "No"]
    st = await manager.update(st["session_id"], {relocate["id"]: "Yes"})
    page = manager._session.page
    assert await page.is_checked("input[value=yes]")
    out = await manager.submit(st["session_id"])
    assert out["result"] == "submitted" and "thanks" in out["url"]


async def test_apply_button_is_pressed_to_find_the_form(manager, site):
    st = await manager.start(f"{site}/landing.html", PROFILE, RESUME)
    assert st["status"] == "awaiting_approval" and st["adapter"] == "generic"
    f = by_label(st)
    assert f["Your name"]["value"] == "Ada Lovelace"
    assert f["E-mail address"]["value"] == "ada@example.com"
    assert f["Mobile number"]["value"] == "+91 98765 43210"
    assert f["Current city"]["value"] == "Pune" and f["Upload CV"]["filled"]
    out = await manager.submit(st["session_id"])
    assert out["result"] == "submitted" and "Thank you for your application" in out["evidence"]


async def test_no_clear_confirmation_is_unconfirmed(manager, site):
    st = await manager.start(f"{site}/silent.html", PROFILE, None)
    manager._session.adapter = GENERIC
    out = await manager.submit(st["session_id"])
    assert out["result"] == "unconfirmed"


@pytest.mark.parametrize(("page", "status"), [("captcha.html", "blocked_captcha"),
                                                ("login.html", "blocked_login")])  # fmt: skip
async def test_captcha_and_login_stop_the_robot(manager, site, page, status):
    st = await manager.start(f"{site}/{page}", PROFILE, RESUME)
    assert st["status"] == status and st["fields"] == []
    assert "browser window" in st["message"]
    with pytest.raises(SessionError):
        await manager.submit(st["session_id"])


async def test_invisible_captcha_badge_does_not_block(manager, site):
    st = await manager.start(f"{site}/invisible_captcha.html", PROFILE, None)
    assert st["status"] == "awaiting_approval"


async def test_page_without_a_form_is_manual(manager, site):
    st = await manager.start(f"{site}/nothing.html", PROFILE, None)
    assert st["status"] == "manual"


async def test_one_session_at_a_time_and_close(manager, site):
    st = await manager.start(f"{site}/silent.html", PROFILE, None)
    with pytest.raises(SessionError) as e:
        await manager.start(f"{site}/landing.html", PROFILE, None)
    assert e.value.status == 409
    workdir = manager._session.workdir
    await manager.close(st["session_id"])
    assert not workdir.exists()  # resume copy deleted
    with pytest.raises(SessionError) as e:
        await manager.get(st["session_id"])
    assert e.value.status == 404
    await manager.start(f"{site}/silent.html", PROFILE, None)  # free again


async def test_expired_session(manager, site, monkeypatch):
    st = await manager.start(f"{site}/silent.html", PROFILE, None)
    monkeypatch.setattr(sessions_mod, "SESSION_TTL", -1)
    with pytest.raises(SessionError) as e:
        await manager.get(st["session_id"])
    assert e.value.status == 410
    await manager.reap()
    assert manager._session is None


async def test_unsupported_sites_are_refused(manager):
    for url in ("https://www.linkedin.com/jobs/view/1", "https://x.wd5.myworkdayjobs.com/job/1"):
        with pytest.raises(SessionError) as e:
            await manager.start(url, PROFILE, None)
        assert e.value.status == 422


# ------------------------------------------------------------------ HTTP layer (no browser)


def test_server_needs_the_token_and_safe_urls(tmp_path):
    app = create_app(Settings(token="s" * 40, headless=True, profile_dir=tmp_path))
    with TestClient(app) as c:
        assert c.get("/health").json()["status"] == "ok"
        assert c.post("/sessions", json={"url": "https://x.example"}).status_code == 401
        bad = c.post("/sessions", json={"url": "https://x.example"},
                     headers={"X-Worker-Token": "wrong"})  # fmt: skip
        assert bad.status_code == 401
        h = {"X-Worker-Token": "s" * 40}
        for url in ("file:///C:/Windows/win.ini", "http://127.0.0.1:8000/", "http://localhost/x",
                    "http://192.168.1.10/", "javascript:alert(1)"):  # fmt: skip
            r = c.post("/sessions", json={"url": url}, headers=h)
            assert r.status_code == 422, url
        assert c.get("/sessions/nope", headers=h).status_code == 404


async def test_form_embedded_in_a_careers_page_is_opened(manager, site, monkeypatch):
    # e.g. company.com/careers/job/?gh_jid=… showing a Greenhouse form in a frame
    monkeypatch.setattr(sessions_mod, "pick_adapter",
                        lambda url: GREENHOUSE if "greenhouse" in url else GENERIC)  # fmt: skip
    st = await manager.start(f"{site}/embedded.html", PROFILE, RESUME)
    assert st["status"] == "awaiting_approval" and st["adapter"] == "greenhouse"
    assert st["url"].endswith("/greenhouse.html")
    assert by_label(st)["First Name"]["value"] == "Ada"


async def test_frame_from_an_unknown_site_is_not_followed(manager, site, monkeypatch):
    monkeypatch.setattr(sessions_mod, "pick_adapter", lambda url: GENERIC)
    st = await manager.start(f"{site}/embedded.html", PROFILE, None)
    assert st["status"] == "manual" and st["url"].endswith("/embedded.html")
