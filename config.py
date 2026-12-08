"""Application configuration for ShubCodeX Portfolio CMS."""

from datetime import timedelta
import os
import secrets


BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def load_local_env(env_path: str | None = None, overwrite_empty: bool = True) -> dict[str, str]:
    """Load key=value pairs from local .env without requiring python-dotenv."""
    target = env_path or os.path.join(BASE_DIR, ".env")
    loaded: dict[str, str] = {}
    if not os.path.exists(target):
        return loaded

    try:
        with open(target, "r", encoding="utf-8-sig") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if not key:
                    continue
                # Strip matching surrounding quotes
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                    value = value[1:-1]
                loaded[key] = value
                current = os.environ.get(key)
                if current is None or (overwrite_empty and current == ""):
                    os.environ[key] = value
    except OSError:
        pass
    return loaded


load_local_env()


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Config:
    """Centralized configuration loaded from environment variables."""

    BASE_DIR = BASE_DIR
    INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_BYTES", str(5 * 1024 * 1024)))

    # Flask / Session security
    FLASK_ENV = os.environ.get("FLASK_ENV", "production" if _env_bool("RENDER") else "development")
    DEBUG = _env_bool("FLASK_DEBUG", default=False)
    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
    HAS_EXPLICIT_SECRET_KEY = bool(os.environ.get("FLASK_SECRET_KEY"))

    SESSION_COOKIE_NAME = "shubcodex_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", default=_env_bool("RENDER", False))
    PERMANENT_SESSION_LIFETIME = timedelta(hours=int(os.environ.get("SESSION_LIFETIME_HOURS", "8")))
    REMEMBER_ME_DAYS = int(os.environ.get("REMEMBER_ME_DAYS", "14"))

    # Admin Authentication
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "skshivam771@gmail.com").strip().lower()
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
    ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "")
    LOGIN_MAX_ATTEMPTS = int(os.environ.get("LOGIN_MAX_ATTEMPTS", "5"))
    LOGIN_LOCKOUT_SECONDS = int(os.environ.get("LOGIN_LOCKOUT_SECONDS", "300"))

    # Google Sheets CMS & Analytics (All tabs inside one single Google Spreadsheet)
    PROJECTS_SHEET_ID = os.environ.get("PROJECTS_SHEET_ID", "").strip()
    PROJECTS_WORKSHEET = os.environ.get("PROJECTS_WORKSHEET", "Projects").strip() or "Projects"
    VISITORS_WORKSHEET = os.environ.get("VISITORS_WORKSHEET", "Visitors").strip() or "Visitors"
    CONTACTS_WORKSHEET = os.environ.get("CONTACTS_WORKSHEET", "Contacts").strip() or "Contacts"
    GOOGLE_SERVICE_ACCOUNT_JSON = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    LEGACY_CREDS_FILE = os.environ.get("GOOGLE_CREDS_FILE", os.path.join(BASE_DIR, "creds.json"))

    # Caching & Reliability
    CMS_CACHE_TTL = int(os.environ.get("CMS_CACHE_TTL", "900"))
    SHEETS_TIMEOUT_SECONDS = int(os.environ.get("SHEETS_TIMEOUT_SECONDS", "15"))
    PUBLIC_SNAPSHOT_PATH = os.path.join(INSTANCE_DIR, "public_cache.json")

    # Mail Configuration (SMTP locally + optional HTTPS API/Webhook for Render Free Tier)
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "smtp.gmail.com")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USE_TLS = _env_bool("MAIL_USE_TLS", True)
    MAIL_USE_SSL = _env_bool("MAIL_USE_SSL", False)
    MAIL_TIMEOUT = int(os.environ.get("MAIL_TIMEOUT", "8"))
    MAIL_USERNAME = os.environ.get("MAIL_USER", "").strip()
    _raw_mail_pass = os.environ.get("MAIL_PASS", "").strip()
    if "gmail.com" in MAIL_SERVER.lower() and len(_raw_mail_pass.replace(" ", "")) == 16 and " " in _raw_mail_pass:
        _raw_mail_pass = _raw_mail_pass.replace(" ", "")
    MAIL_PASSWORD = _raw_mail_pass
    MAIL_DEFAULT_SENDER = ("Shubham Kumar", MAIL_USERNAME)
    EMAIL_WEBHOOK_URL = os.environ.get("EMAIL_WEBHOOK_URL", "").strip()
    EMAIL_WEBHOOK_SECRET = os.environ.get("EMAIL_WEBHOOK_SECRET", "").strip()
    RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
    RESEND_FROM_EMAIL = os.environ.get("RESEND_FROM_EMAIL", "").strip()

    # Optional External Image Upload (Cloudinary)
    CLOUDINARY_CLOUD_NAME = os.environ.get("CLOUDINARY_CLOUD_NAME", "").strip()
    CLOUDINARY_API_KEY = os.environ.get("CLOUDINARY_API_KEY", "").strip()
    CLOUDINARY_API_SECRET = os.environ.get("CLOUDINARY_API_SECRET", "").strip()

    # Gemini AI Project Auto-Fill (GitHub Repo Analyzer)
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.6-flash").strip() or "gemini-3.6-flash"
    GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
