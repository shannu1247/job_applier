"""Start the browser helper on your machine:

    .venv\\Scripts\\python.exe -m browser_worker

It must run on your computer (not in Docker) so the browser window is visible to you.
"""

import logging

import uvicorn

from browser_worker.config import load_settings
from browser_worker.server import create_app


def main() -> None:
    settings = load_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    print(
        f"Browser helper on http://{settings.host}:{settings.port} "  # noqa: T201
        f"({'hidden' if settings.headless else 'visible'} browser). Keep this window open."
    )
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
