"""Application configuration loaded from environment variables."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env")

BACKEND_BASE_URL = os.getenv("BACKEND_BASE_URL", "http://localhost:8000").strip()
if not BACKEND_BASE_URL:
    BACKEND_BASE_URL = "http://localhost:8000"
