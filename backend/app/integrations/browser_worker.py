"""HTTP client for the browser helper (browser_worker/ at the project root).

The helper runs on your computer, outside Docker, so the browser window is visible.
Every call carries the shared token. Nothing here logs field values or the token.
"""

from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import AppError

START_TIMEOUT = httpx.Timeout(10.0, read=120.0)  # opening and filling a page takes a while
SUBMIT_TIMEOUT = httpx.Timeout(10.0, read=90.0)
SHORT_TIMEOUT = httpx.Timeout(5.0, read=60.0)

HOW_TO_START = (
    "Start the browser helper on your computer: in the project folder run "
    "'.venv\\Scripts\\python.exe -m browser_worker' and keep that window open."
)


class WorkerNotConfiguredError(AppError):
    status_code = 503


class WorkerUnavailableError(AppError):
    """The helper could not be reached (not running, or wrong address)."""

    status_code = 503


class WorkerError(AppError):
    """The helper answered with an error; `status_code` mirrors its answer."""

    def __init__(self, detail: str, status: int) -> None:
        super().__init__(detail)
        self.status_code = status if 400 <= status < 600 else 502


class WorkerTimeoutError(AppError):
    """The helper took too long to answer. The action may or may not have happened."""

    status_code = 504


def _config() -> tuple[str, str]:
    s = get_settings()
    token = s.browser_worker_token.get_secret_value() if s.browser_worker_token else ""
    if len(token) < 32:
        raise WorkerNotConfiguredError(
            "The browser helper is not set up: put BROWSER_WORKER_TOKEN (32+ characters) "
            "in .env, then restart the app and the helper."
        )
    return s.browser_worker_url.rstrip("/"), token


def _detail(r: httpx.Response) -> str:
    try:
        d = r.json().get("detail")
    except ValueError:
        d = None
    if isinstance(d, str) and d:
        return d[:500]
    return f"The browser helper answered with an error ({r.status_code})."


def _call(method: str, path: str, timeout: httpx.Timeout, json: Any = None) -> Any:
    base, token = _config()
    try:
        r = httpx.request(method, base + path, json=json, timeout=timeout,
                          headers={"X-Worker-Token": token})  # fmt: skip
    except (httpx.ConnectError, httpx.ConnectTimeout) as e:
        raise WorkerUnavailableError(f"The browser helper is not running. {HOW_TO_START}") from e
    except httpx.TimeoutException as e:
        raise WorkerTimeoutError("The browser helper took too long to answer.") from e
    except httpx.HTTPError as e:
        raise WorkerUnavailableError(f"Could not talk to the browser helper. {HOW_TO_START}") from e
    if r.status_code == 401:
        raise WorkerError(
            "The browser helper refused the token: BROWSER_WORKER_TOKEN must be the same "
            "for the app and the helper.",
            502,
        )
    if r.status_code >= 400:
        raise WorkerError(_detail(r), r.status_code)
    return r.json() if r.content else None


def health() -> dict[str, Any]:
    base, _ = _config()
    try:
        r = httpx.get(base + "/health", timeout=SHORT_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError as e:
        raise WorkerUnavailableError(f"The browser helper is not running. {HOW_TO_START}") from e


def start(url: str, profile: dict[str, str | None], resume: dict[str, str] | None) -> dict:
    return _call("POST", "/sessions", START_TIMEOUT,
                 {"url": url, "profile": profile, "resume": resume})  # fmt: skip


def get(session_id: str) -> dict:
    return _call("GET", f"/sessions/{session_id}", SHORT_TIMEOUT)


def update(session_id: str, values: dict[str, str]) -> dict:
    return _call("PATCH", f"/sessions/{session_id}/fields", SHORT_TIMEOUT, {"values": values})


def submit(session_id: str) -> dict:
    return _call("POST", f"/sessions/{session_id}/submit", SUBMIT_TIMEOUT)


def close(session_id: str) -> None:
    _call("DELETE", f"/sessions/{session_id}", SHORT_TIMEOUT)
