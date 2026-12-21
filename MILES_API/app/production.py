"""Only supported entry point for the packaged system service."""
import os

if os.environ.get("MILES_ENV") != "production":
    raise RuntimeError("Explicit production environment required")

os.umask(0o077)

from app.config import settings  # noqa: E402

if settings.MILES_ENV != "production":
    raise RuntimeError("Production settings required")

from app.main import app  # noqa: E402,F401
