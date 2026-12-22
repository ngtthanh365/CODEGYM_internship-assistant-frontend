
"""Application configuration loaded from environment variables and Streamlit Secrets."""

import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env")

DEFAULT_BACKEND_URL = "http://localhost:8000"

# Read BACKEND_BASE_URL from Streamlit Secrets (if available).
try:
    secrets_backend_url = st.secrets.get("BACKEND_BASE_URL")
except Exception:
    # Streamlit Secrets may not exist in local or pytest environments.
    secrets_backend_url = None

# Priority: environment variable > Streamlit Secrets > default URL.
BACKEND_BASE_URL = (
    os.getenv("BACKEND_BASE_URL")
    or secrets_backend_url
    or DEFAULT_BACKEND_URL
).strip()

if not BACKEND_BASE_URL:
    BACKEND_BASE_URL = DEFAULT_BACKEND_URL

BACKEND_BASE_URL = BACKEND_BASE_URL.rstrip("/")
