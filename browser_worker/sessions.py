"""Live browser sessions, kept open between "fill" and your approval (PLAN R3).

One session at a time, closed after 20 minutes (or when you finish or cancel). The
browser is visible on your screen by default, so you can watch it and finish CAPTCHA or
login steps by hand. Cookies live in browser_profiles/ (git-ignored), never sent anywhere.
"""

import asyncio
import base64
import logging
import re
import secrets
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright

from browser_worker import page as pg
from browser_worker.adapters import Adapter, pick_adapter
from browser_worker.config import Settings
from browser_worker.field_mapper import SOURCE_NEEDS_YOU, SOURCE_YOU

logger = logging.getLogger(__name__)

SESSION_TTL = 20 * 60


class SessionError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class Session:
    id: str
    url: str
    adapter: Adapter
    context: BrowserContext
    page: Page
    workdir: Path
    resume_path: Path | None
    started: float = field(default_factory=time.monotonic)
    status: str = "filling"
    fields: list[pg.Field] = field(default_factory=list)
    message: str = ""
    submitted: bool = False  # submit was pressed once: never again

    @property
    def expired(self) -> bool:
        return time.monotonic() - self.started > SESSION_TTL


def _safe_name(name: str) -> str:
    name = re.sub(r"[^\w.\- ]", "_", Path(name).name).strip() or "resume.pdf"
    return name if name.lower().endswith(".pdf") else name + ".pdf"


class SessionManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._pw: Playwright | None = None
        self._session: Session | None = None
        self._lock = asyncio.Lock()

    # ---------------------------------------------------------- lifecycle

    async def _playwright(self) -> Playwright:
        if self._pw is None:
            self._pw = await async_playwright().start()
        return self._pw

    async def shutdown(self) -> None:
        if self._session:
            await self._close(self._session)
        if self._pw:
            await self._pw.stop()
            self._pw = None

    async def reap(self) -> None:
        """Close an expired session (called every 30 s)."""
        async with self._lock:
            if self._session and self._session.expired:
                logger.info("session expired", extra={"session": self._session.id})
                await self._close(self._session)

    async def _close(self, s: Session) -> None:
        try:
            await s.context.close()
        except Exception:  # noqa: BLE001, S110 (already closed by you)
            pass
        shutil.rmtree(s.workdir, ignore_errors=True)
        if self._session is s:
            self._session = None

    def _get(self, session_id: str) -> Session:
        s = self._session
        if s is None or not secrets.compare_digest(s.id, session_id):
            raise SessionError(404, "This browser session has ended. Start again.")
        if s.expired:
            raise SessionError(410, "The browser session timed out after 20 minutes. Start again.")
        return s

    # ---------------------------------------------------------- actions

    async def start(self, url: str, profile: dict[str, Any], resume: dict | None) -> dict:
        async with self._lock:
            if self._session and not self._session.expired:
                raise SessionError(
                    409, "Another application is open in the browser. Finish or cancel it first."
                )
            if self._session:
                await self._close(self._session)
            adapter = pick_adapter(url)
            if not adapter.supported:
                raise SessionError(422, adapter.unsupported_reason)

            workdir = Path(tempfile.mkdtemp(prefix="ja-session-"))
            resume_path = None
            if resume:
                resume_path = workdir / _safe_name(resume.get("filename") or "resume.pdf")
                resume_path.write_bytes(base64.b64decode(resume["content_b64"]))
            pw = await self._playwright()
            profile_dir = self.settings.profile_dir
            profile_dir.mkdir(parents=True, exist_ok=True)
            context = await pw.chromium.launch_persistent_context(
                str(profile_dir), headless=self.settings.headless,
                viewport={"width": 1280, "height": 900}, accept_downloads=False,
            )  # fmt: skip
            page = context.pages[0] if context.pages else await context.new_page()
            s = Session(id=secrets.token_urlsafe(16), url=url, adapter=adapter, context=context,
                        page=page, workdir=workdir, resume_path=resume_path)  # fmt: skip
            self._session = s
            try:
                await page.goto(adapter.form_url(url), wait_until="domcontentloaded",
                                timeout=30_000)  # fmt: skip
                await pg.settle(page)
                return await self._fill_new(s, profile)
            except SessionError:
                raise
            except Exception as e:  # noqa: BLE001
                logger.warning("start failed", extra={"error": type(e).__name__})
                s.status = "failed"
                s.message = "The page could not be opened or read. It is still open in the browser."
                return await self.state(s)

    async def _fill_new(self, s: Session, profile: dict[str, Any]) -> dict:
        kind = await pg.blocker(s.page)
        if kind:
            return await self._blocked(s, kind)
        s.fields = await pg.find_form(s.page)
        if not [f for f in s.fields if f.type != "file"] and await self._open_embedded(s):
            s.fields = await pg.find_form(s.page)
        kind = await pg.blocker(s.page)
        if kind:
            return await self._blocked(s, kind)
        if not [f for f in s.fields if f.type != "file"]:
            s.status = "manual"
            s.message = "No application form was found on this page. Apply in the browser yourself."
            return await self.state(s)
        pg.plan_values(s.fields, s.adapter, profile, s.resume_path is not None)
        await pg.fill(s.page, s.fields, s.resume_path)
        s.status = "awaiting_approval"
        missing = [f for f in s.fields if f.required and not f.filled]
        s.message = (
            f"{len(missing)} required field(s) still need you." if missing
            else "Filled. Check every field, then approve to submit."
        )  # fmt: skip
        return await self.state(s)

    async def _open_embedded(self, s: Session) -> bool:
        """A company careers page that embeds a Greenhouse or Lever form in a frame
        (e.g. `?gh_jid=`): open that form directly. Only known job-site hosts, so the
        helper never follows a frame to some other address."""
        for src in await pg.frame_urls(s.page):
            a = pick_adapter(src)
            if not a.supported or a.name == "generic":
                continue
            if not src.startswith("https://") and not self.settings.allow_local:
                continue
            try:
                await s.page.goto(a.form_url(src), wait_until="domcontentloaded", timeout=30_000)
            except Exception:  # noqa: BLE001
                logger.warning("embedded form did not open", extra={"adapter": a.name})
                return False
            await pg.settle(s.page)
            s.adapter = a
            return True
        return False

    async def _blocked(self, s: Session, kind: str) -> dict:
        s.status = "blocked_login" if kind == "login" else "blocked_captcha"
        s.message = {
            "login": "The site wants you to log in or create an account. Do that in the browser "
                     "window, finish the application there, then tell the app.",
            "captcha": "The site shows a CAPTCHA. The app never solves these: finish in the "
                       "browser window, then tell the app.",
        }.get(kind, "The site is checking for bots. Finish in the browser window, "
                   "then tell the app.")  # fmt: skip
        return await self.state(s)

    async def state(self, s: Session, with_shot: bool = True) -> dict:
        shot = await pg.screenshot(s.page) if with_shot else b""
        return {
            "session_id": s.id,
            "adapter": s.adapter.name,
            "status": s.status,
            "message": s.message,
            "url": s.page.url,
            "page_title": await s.page.title(),
            "fields": [f.out() for f in s.fields],
            "screenshot_b64": base64.b64encode(shot).decode() if shot else None,
        }

    async def get(self, session_id: str) -> dict:
        async with self._lock:
            return await self.state(self._get(session_id))

    async def update(self, session_id: str, values: dict[str, str]) -> dict:
        """Your edits from the review screen, typed into the page."""
        async with self._lock:
            s = self._get(session_id)
            if s.status != "awaiting_approval":
                raise SessionError(409, "Fields can be changed only before you approve.")
            by_id = {f.id: f for f in s.fields}
            changed = []
            for fid, value in values.items():
                f = by_id.get(fid)
                if f is None:
                    raise SessionError(422, f"Unknown field {fid}")
                f.value = value
                f.source = SOURCE_YOU if value.strip() else SOURCE_NEEDS_YOU
                f.note = "" if value.strip() else "Left empty by you."
                changed.append(f)
            await pg.fill(s.page, changed, s.resume_path)
            return await self.state(s)

    async def submit(self, session_id: str) -> dict:
        async with self._lock:
            s = self._get(session_id)
            if s.submitted:
                raise SessionError(409, "Submit was already pressed for this application.")
            if s.status != "awaiting_approval":
                raise SessionError(409, "Only a filled form waiting for approval can be submitted.")
            kind = await pg.blocker(s.page)
            if kind:
                return {**await self._blocked(s, kind), "result": s.status, "evidence": None,
                        "errors": []}  # fmt: skip
            s.submitted = True
            s.status = "submitting"
            outcome = await pg.submit(s.page, s.adapter)
            s.status = outcome["result"]
            s.message = {
                "submitted": "The site confirmed your application.",
                "unconfirmed": "Submitted, but the site showed no clear confirmation. Check the "
                               "browser window and tell the app what you see.",
                "failed": "The site did not accept the form. See the problems listed; fix them "
                          "in the browser window and submit there, then tell the app.",
                "blocked_captcha": "The site asked for a CAPTCHA. Solve it in the browser window, "
                                   "then tell the app.",
            }[s.status]  # fmt: skip
            return {**await self.state(s), **outcome}

    async def close(self, session_id: str) -> None:
        async with self._lock:
            s = self._session
            if s and secrets.compare_digest(s.id, session_id):
                await self._close(s)
