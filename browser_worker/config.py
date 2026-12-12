"""Browser helper settings, from the project's .env (or the environment)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    token: str
    host: str = "127.0.0.1"
    port: int = 8765
    headless: bool = False  # visible by default: you watch it and finish CAPTCHAs yourself
    profile_dir: Path = ROOT / "browser_profiles" / "default"
    allow_local: bool = False  # tests only: allow http://127.0.0.1 pages


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    token = os.environ.get("BROWSER_WORKER_TOKEN", "")
    if len(token) < 32:
        raise SystemExit(
            "BROWSER_WORKER_TOKEN is missing or shorter than 32 characters in .env. "
            "Make one with: .venv\\Scripts\\python.exe -c "
            '"import secrets;print(secrets.token_urlsafe(32))"'
        )
    return Settings(
        token=token,
        host=os.environ.get("BROWSER_WORKER_HOST", "127.0.0.1"),
        port=int(os.environ.get("BROWSER_WORKER_PORT", "8765")),
        headless=os.environ.get("BROWSER_HEADLESS", "false").lower() in ("1", "true", "yes"),
    )
