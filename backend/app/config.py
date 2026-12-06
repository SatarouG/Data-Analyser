"""Central configuration. All secrets come from environment variables."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


DATA_DIR = Path(_env("DA_DATA_DIR", str(BASE_DIR / "var")))
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR = DATA_DIR / "datasets"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "app.db"

# JWT signing secret. In production this MUST be set. In dev we persist a random
# secret to disk so sessions survive restarts, but never hardcode one.
_secret = _env("DA_JWT_SECRET")
if not _secret:
    secret_file = DATA_DIR / ".jwt_secret"
    if secret_file.exists():
        _secret = secret_file.read_text().strip()
    else:
        _secret = secrets.token_urlsafe(64)
        secret_file.write_text(_secret)
        try:
            os.chmod(secret_file, 0o600)
        except OSError:
            pass
JWT_SECRET: str = _secret
JWT_ALG = "HS256"
SESSION_HOURS = int(_env("DA_SESSION_HOURS", "12"))
REMEMBER_DAYS = int(_env("DA_REMEMBER_DAYS", "30"))
COOKIE_SECURE = _env("DA_COOKIE_SECURE", "false").lower() == "true"
COOKIE_NAME = "da_session"

MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB per file
ALLOWED_EXTENSIONS = {".xlsx", ".xls", ".xlsm", ".csv", ".tsv", ".ods", ".json"}
DATASET_TTL_DAYS = int(_env("DA_DATASET_TTL_DAYS", "7"))
MAX_DATASETS_PER_USER = int(_env("DA_MAX_DATASETS", "20"))

APP_URL = _env("DA_APP_URL", "http://localhost:8000")

# Password-reset e-mail delivery (optional). Without SMTP the reset link is written
# to the server log so an administrator can deliver it.
SMTP_HOST = _env("DA_SMTP_HOST")
SMTP_PORT = int(_env("DA_SMTP_PORT", "587"))
SMTP_USER = _env("DA_SMTP_USER")
SMTP_PASSWORD = _env("DA_SMTP_PASSWORD")
SMTP_FROM = _env("DA_SMTP_FROM", "no-reply@data-analyser.local")
EXPOSE_RESET_LINK_IN_DEV = _env("DA_DEV_EXPOSE_RESET_LINK", "false").lower() == "true"

# Optional LLM for the AI Data Assistant's natural-language phrasing.
ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = _env("DA_ANTHROPIC_MODEL", "claude-sonnet-4-5")

# Engine compute limits (keep the app responsive)
ML_MAX_ROWS = int(_env("DA_ML_MAX_ROWS", "50000"))
ANOMALY_MAX_ROWS = int(_env("DA_ANOMALY_MAX_ROWS", "100000"))
OPTUNA_TRIALS = int(_env("DA_OPTUNA_TRIALS", "15"))
OPTUNA_TIMEOUT_S = int(_env("DA_OPTUNA_TIMEOUT", "25"))

ALLOWED_ORIGINS = [o.strip() for o in (_env("DA_ALLOWED_ORIGINS", "") or "").split(",") if o.strip()]

SIGNUP_LIMIT_PER_HOUR = int(_env("DA_SIGNUP_LIMIT_PER_HOUR", "10"))

# Private-company access control. Comma-separated e-mail domains allowed to create an
# account (e.g. "acme.com,acme.co.uk"). Empty = any domain. SIGNUP_ENABLED=false closes
# self-registration entirely.
ALLOWED_EMAIL_DOMAINS = [d.strip().lower().lstrip("@") for d in (_env("DA_ALLOWED_EMAIL_DOMAINS", "") or "").split(",") if d.strip()]
SIGNUP_ENABLED = _env("DA_SIGNUP_ENABLED", "true").lower() != "false"
