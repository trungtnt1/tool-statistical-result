"""Vercel / ASGI entrypoint: exposes the report API + web as the top-level `app`.

Run locally with `python -m uv run vietlott-api` (or `uvicorn main:app`).
"""

import sys
from pathlib import Path

# the package lives in src/ and may not be installed (e.g. on Vercel)
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from vietlott.api.app import app  # noqa: E402

__all__ = ["app"]
