"""Run the API server: `python -m cargomind` (used by `make dev`)."""

from __future__ import annotations

import os

import uvicorn

from cargomind.config import get_settings
from cargomind.logging_config import configure_logging


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.secret_values())
    reload = os.environ.get("CARGOMIND_RELOAD") == "1"
    uvicorn.run(
        "cargomind.main:create_app",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
        log_config=None,
        access_log=False,
        reload=reload,
        reload_dirs=[os.path.dirname(os.path.dirname(__file__))] if reload else None,
    )


if __name__ == "__main__":
    main()
