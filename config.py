"""
config.py — Centralized configuration & environment loader for FRIDAY 3.0.

Loads `.env` from the project root using python-dotenv.
Validates credentials securely without ever exposing or logging secrets.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Tuple

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

# Load environment file if present
load_dotenv(dotenv_path=ENV_PATH)

# Gemini AI configuration
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

# Supabase Memory System configuration
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()

# Email integration configuration (n8n webhook + optional Gmail IMAP)
try:
    EMAIL_WEBHOOK_PORT = int(os.getenv("EMAIL_WEBHOOK_PORT", "8765"))
except ValueError:
    EMAIL_WEBHOOK_PORT = 8765

EMAIL_WEBHOOK_HOST = os.getenv("EMAIL_WEBHOOK_HOST", "127.0.0.1").strip() or "127.0.0.1"
EMAIL_WEBHOOK_SECRET = os.getenv("EMAIL_WEBHOOK_SECRET", "").strip()
EMAIL_ADDRESS = os.getenv("EMAIL_ADDRESS", "").strip()
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD", "").strip()
EMAIL_IMAP_HOST = os.getenv("EMAIL_IMAP_HOST", "imap.gmail.com").strip() or "imap.gmail.com"
try:
    EMAIL_POLL_INTERVAL = max(30, int(os.getenv("EMAIL_POLL_INTERVAL", "120")))
except ValueError:
    EMAIL_POLL_INTERVAL = 120


def mask_secret(secret: str) -> str:
    """Mask secret key showing only prefix/suffix for debug visibility."""
    if not secret:
        return "<not set>"
    if len(secret) <= 8:
        return "********"
    return f"{secret[:4]}...{secret[-4:]}"


def validate_config() -> Tuple[bool, List[str], Dict[str, str]]:
    """
    Validate presence of required configuration.
    Returns: (is_valid, list_of_warnings, status_dict)
    """
    warnings: List[str] = []
    status: Dict[str, str] = {
        "gemini_configured": "NO",
        "gemini_model": GEMINI_MODEL,
        "supabase_configured": "NO",
        "email_webhook_port": str(EMAIL_WEBHOOK_PORT),
    }

    if not GEMINI_API_KEY:
        warnings.append("GEMINI_API_KEY is missing in .env. Natural language intelligence will use offline rule-based fallback.")
    else:
        status["gemini_configured"] = "YES"

    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        warnings.append("SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY missing in .env. Memory will use local fallback.")
    else:
        status["supabase_configured"] = "YES"

    is_valid = bool(GEMINI_API_KEY and SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)
    return is_valid, warnings, status
