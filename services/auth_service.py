"""Authentication, session management, CSRF protection, and rate limiting."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from functools import wraps
import hmac
import logging
import secrets
import threading
import time
from typing import Callable, Optional, Tuple

from flask import current_app, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

logger = logging.getLogger(__name__)


class AuthService:
    """Handles admin authentication, password hashing, CSRF, and login throttling."""

    def __init__(
        self,
        admin_email: str,
        admin_password: str = "",
        admin_password_hash: str = "",
        max_attempts: int = 5,
        lockout_seconds: int = 300,
    ):
        self.admin_email = (admin_email or "skshivam771@gmail.com").strip().lower()
        self.max_attempts = max_attempts
        self.lockout_seconds = lockout_seconds
        self._lock = threading.RLock()
        self._failed_attempts: dict[str, list[float]] = defaultdict(list)

        if admin_password_hash:
            self._password_hash = admin_password_hash.strip()
        elif admin_password:
            self._password_hash = generate_password_hash(admin_password, method="pbkdf2:sha256")
        else:
            self._password_hash = ""
            logger.warning(
                "ADMIN_PASSWORD is not set. Admin login will remain disabled until configured."
            )

    def _reload_env_if_unconfigured(self) -> None:
        """If server started before .env was saved, pick up ADMIN_PASSWORD from local .env."""
        with self._lock:
            if self._password_hash:
                return
            try:
                from config import load_local_env
                env_vals = load_local_env()
            except Exception:
                return
            env_email = (env_vals.get("ADMIN_EMAIL") or "").strip().lower()
            if env_email:
                self.admin_email = env_email
            pw_hash = (env_vals.get("ADMIN_PASSWORD_HASH") or "").strip()
            pw_plain = env_vals.get("ADMIN_PASSWORD") or ""
            if pw_hash:
                self._password_hash = pw_hash
            elif pw_plain:
                self._password_hash = generate_password_hash(pw_plain, method="pbkdf2:sha256")

    @property
    def is_configured(self) -> bool:
        self._reload_env_if_unconfigured()
        with self._lock:
            return bool(self.admin_email and self._password_hash)

    def _client_ip(self) -> str:
        forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        return forwarded or (request.remote_addr or "unknown")

    def _throttle_keys(self, email: str) -> Tuple[str, str]:
        ip = self._client_ip()
        return f"ip:{ip}", f"ip_email:{ip}:{(email or '').strip().lower()}"

    def is_locked_out(self, email: str) -> Tuple[bool, int]:
        """Return (locked, retry_after_seconds) if attempts exceeded."""
        now = time.time()
        with self._lock:
            max_retry = 0
            for key in self._throttle_keys(email):
                timestamps = [t for t in self._failed_attempts[key] if now - t < self.lockout_seconds]
                self._failed_attempts[key] = timestamps
                if len(timestamps) >= self.max_attempts:
                    retry = int(self.lockout_seconds - (now - timestamps[0])) + 1
                    max_retry = max(max_retry, retry)
            return max_retry > 0, max_retry

    def record_failure(self, email: str) -> None:
        now = time.time()
        with self._lock:
            for key in self._throttle_keys(email):
                self._failed_attempts[key].append(now)

    def clear_failures(self, email: str) -> None:
        with self._lock:
            for key in self._throttle_keys(email):
                self._failed_attempts.pop(key, None)

    def verify_credentials(self, email: str, password: str) -> Tuple[bool, Optional[str], int]:
        """Verify admin email and password with throttling. Returns (ok, error_msg, http_status)."""
        if not self.is_configured:
            return (
                False,
                "Admin password is not configured on the server. Set ADMIN_PASSWORD environment variable.",
                503,
            )

        cleaned_email = (email or "").strip().lower()
        locked, retry_after = self.is_locked_out(cleaned_email)
        if locked:
            return (
                False,
                f"Too many failed login attempts. Please try again in {retry_after} seconds.",
                429,
            )

        email_ok = hmac.compare_digest(cleaned_email, self.admin_email)
        with self._lock:
            current_hash = self._password_hash
        password_ok = bool(password) and check_password_hash(current_hash, password)

        if email_ok and password_ok:
            self.clear_failures(cleaned_email)
            return True, None, 200

        self.record_failure(cleaned_email)
        return False, "Invalid email or password.", 401

    def login_user(self, remember: bool = False) -> None:
        """Establish authenticated admin session and rotate CSRF token."""
        now_ts = int(time.time())
        session.clear()
        session["admin_authenticated"] = True
        session["admin_email"] = self.admin_email
        session["admin_login_at"] = now_ts
        session["admin_last_seen"] = now_ts
        session["admin_remember"] = bool(remember)
        session["_csrf_token"] = secrets.token_urlsafe(32)
        session.permanent = True

    def logout_user(self) -> None:
        """Clear admin session."""
        session.clear()

    def is_authenticated(self) -> bool:
        """Check whether the current session is valid and unexpired."""
        if not session.get("admin_authenticated"):
            return False
        if not hmac.compare_digest(str(session.get("admin_email", "")).lower(), self.admin_email):
            session.clear()
            return False

        now_ts = int(time.time())
        login_at = int(session.get("admin_login_at", 0) or 0)
        last_seen = int(session.get("admin_last_seen", 0) or 0)
        remember = bool(session.get("admin_remember", False))

        if remember:
            max_age = current_app.config.get("REMEMBER_ME_DAYS", 14) * 86400
            if now_ts - login_at > max_age:
                session.clear()
                return False
        else:
            lifetime_seconds = int(current_app.config["PERMANENT_SESSION_LIFETIME"].total_seconds())
            if now_ts - last_seen > lifetime_seconds:
                session.clear()
                return False

        session["admin_last_seen"] = now_ts
        return True

    def update_password(self, current_password: str, new_password: str) -> Tuple[bool, str, str]:
        """Update runtime password hash after verifying current password.

        Returns (success, message, new_hash_for_env).
        """
        if not self.is_configured:
            return False, "Admin password is not configured.", ""
        with self._lock:
            if not check_password_hash(self._password_hash, current_password or ""):
                return False, "Current password is incorrect.", ""
            if len(new_password or "") < 10:
                return False, "New password must be at least 10 characters long.", ""
            new_hash = generate_password_hash(new_password, method="pbkdf2:sha256")
            self._password_hash = new_hash
        return (
            True,
            "Admin password updated for the running instance. Update ADMIN_PASSWORD or ADMIN_PASSWORD_HASH in your environment variables to persist across restarts.",
            new_hash,
        )


def get_csrf_token() -> str:
    """Return or generate per-session CSRF token."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def verify_csrf_token() -> bool:
    """Validate CSRF token from form field or X-CSRF-Token header."""
    session_token = session.get("_csrf_token")
    if not session_token:
        return False
    submitted = (
        request.headers.get("X-CSRF-Token")
        or request.form.get("csrf_token")
        or (request.get_json(silent=True) or {}).get("csrf_token")
        or ""
    )
    if not submitted:
        return False
    return hmac.compare_digest(str(session_token), str(submitted))


def admin_required(view: Callable) -> Callable:
    """Decorator protecting server-rendered admin HTML pages."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        auth_service: AuthService = current_app.extensions["auth_service"]
        if not auth_service.is_authenticated():
            return redirect(url_for("admin.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def api_admin_required(view: Callable) -> Callable:
    """Decorator protecting JSON admin API endpoints."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        auth_service: AuthService = current_app.extensions["auth_service"]
        if not auth_service.is_authenticated():
            return jsonify({"status": "error", "message": "Authentication required."}), 401
        return view(*args, **kwargs)

    return wrapped


def csrf_protected(view: Callable) -> Callable:
    """Decorator enforcing CSRF validation on state-changing requests."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not verify_csrf_token():
                if request.path.startswith("/admin/api/") or request.is_json:
                    return jsonify({"status": "error", "message": "Invalid or missing CSRF token."}), 403
                return "Invalid or missing CSRF token.", 403
        return view(*args, **kwargs)

    return wrapped


def format_session_timestamp(ts: int) -> str:
    """Format UNIX timestamp as readable UTC string."""
    if not ts:
        return "-"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
