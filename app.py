"""Application entrypoint and Flask app factory for ShubCodeX Portfolio CMS."""

from __future__ import annotations

import gzip
import logging
import os
import threading
from typing import Any, Dict, cast
from flask import Flask, request
from flask_mail import Mail
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from routes.admin import admin_bp
from routes.api import api_bp
from routes.public import public_bp
from services.analytics_service import AnalyticsService
from services.auth_service import AuthService, get_csrf_token
from services.cache_service import CacheService
from services.education_service import EducationService
from services.experience_service import ExperienceService
from services.gemini_project_service import GeminiProjectService
from services.google_sheets import GoogleSheetsClient
from services.image_service import ImageService
from services.ongoing_projects_service import OngoingProjectsService
from services.profile_service import ProfileService
from services.project_service import ProjectService
from services.reels_service import ReelsService
from services.content_pages_service import ContentPagesService
from services.services_cms_service import ServicesCmsService
from services.settings_service import SettingsService
from services.skills_service import SkillsService


def configure_logging(app: Flask) -> None:
    log_level = logging.DEBUG if app.config.get("DEBUG") else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def create_app(config_overrides: dict | None = None) -> Flask:
    """Create and configure the ShubCodeX Portfolio CMS Flask application."""
    app = Flask(
        __name__,
        static_url_path="/static",
        static_folder="static",
        template_folder="templates",
    )
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    # Support Render / reverse proxy headers for HTTPS & client IP detection
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    configure_logging(app)
    logger = logging.getLogger(__name__)

    if not app.config.get("HAS_EXPLICIT_SECRET_KEY") and app.config.get("FLASK_ENV") == "production":
        logger.warning(
            "FLASK_SECRET_KEY is not explicitly set. Set FLASK_SECRET_KEY in environment variables for persistent sessions."
        )

    # Initialize Mail
    mail = Mail(app)
    app.extensions["mail"] = mail

    # Initialize Cache & Google Sheets
    cache_service = CacheService(
        ttl_seconds=app.config["CMS_CACHE_TTL"],
        snapshot_path=app.config["PUBLIC_SNAPSHOT_PATH"],
    )
    sheets_client = GoogleSheetsClient(
        spreadsheet_id=app.config["PROJECTS_SHEET_ID"],
        service_account_json=app.config["GOOGLE_SERVICE_ACCOUNT_JSON"],
        legacy_creds_file=app.config["LEGACY_CREDS_FILE"],
        timeout_seconds=app.config["SHEETS_TIMEOUT_SECONDS"],
    )

    auth_service = AuthService(
        admin_email=app.config["ADMIN_EMAIL"],
        admin_password=app.config["ADMIN_PASSWORD"],
        admin_password_hash=app.config["ADMIN_PASSWORD_HASH"],
        max_attempts=app.config["LOGIN_MAX_ATTEMPTS"],
        lockout_seconds=app.config["LOGIN_LOCKOUT_SECONDS"],
    )

    # Domain Services
    app.extensions["cache_service"] = cache_service
    app.extensions["sheets_client"] = sheets_client
    app.extensions["auth_service"] = auth_service
    app.extensions["cms_refresh_lock"] = threading.Lock()
    app.extensions["cms_bg_refreshing"] = False
    app.extensions["project_service"] = ProjectService(
        sheets_client=sheets_client,
        cache=cache_service,
        worksheet_name=app.config["PROJECTS_WORKSHEET"],
    )
    app.extensions["ongoing_projects_service"] = OngoingProjectsService(
        sheets_client=sheets_client,
        cache=cache_service,
    )
    app.extensions["reels_service"] = ReelsService(
        sheets_client=sheets_client,
        cache=cache_service,
    )
    app.extensions["content_pages_service"] = ContentPagesService(
        sheets_client=sheets_client,
        cache=cache_service,
        local_dir=os.path.join(app.config["INSTANCE_DIR"], "content_pages"),
    )
    app.extensions["profile_service"] = ProfileService(sheets_client=sheets_client, cache=cache_service)
    app.extensions["skills_service"] = SkillsService(sheets_client=sheets_client, cache=cache_service)
    app.extensions["experience_service"] = ExperienceService(sheets_client=sheets_client, cache=cache_service)
    app.extensions["education_service"] = EducationService(sheets_client=sheets_client, cache=cache_service)
    app.extensions["services_cms_service"] = ServicesCmsService(sheets_client=sheets_client, cache=cache_service)
    app.extensions["settings_service"] = SettingsService(sheets_client=sheets_client, cache=cache_service)
    app.extensions["analytics_service"] = AnalyticsService(
        sheets_client=sheets_client,
        cache=cache_service,
        visitors_worksheet=app.config["VISITORS_WORKSHEET"],
        contacts_worksheet=app.config["CONTACTS_WORKSHEET"],
    )
    app.extensions["image_service"] = ImageService(
        local_upload_folder=app.config["UPLOAD_FOLDER"],
        cloudinary_cloud_name=app.config["CLOUDINARY_CLOUD_NAME"],
        cloudinary_api_key=app.config["CLOUDINARY_API_KEY"],
        cloudinary_api_secret=app.config["CLOUDINARY_API_SECRET"],
        max_bytes=app.config["MAX_CONTENT_LENGTH"],
    )
    app.extensions["gemini_project_service"] = GeminiProjectService(
        api_key=app.config["GEMINI_API_KEY"],
        model=app.config["GEMINI_MODEL"],
        github_token=app.config["GITHUB_TOKEN"],
    )

    # Register Blueprints
    app.register_blueprint(public_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(admin_bp)

    # Template globals
    template_globals = cast(Dict[str, Any], app.jinja_env.globals)
    template_globals["csrf_token"] = get_csrf_token

    def asset_url(filename: str) -> str:
        from flask import url_for
        full_path = os.path.join(app.static_folder or "", filename)
        try:
            ver = int(os.path.getmtime(full_path))
        except OSError:
            ver = 1
        return url_for("static", filename=filename, v=ver)

    template_globals["asset_url"] = asset_url
    template_globals["empty_image_url"] = (
        "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='260' viewBox='0 0 400 260'%3E"
        "%3Crect width='400' height='260' fill='%23161c2e'/%3E"
        "%3Ccircle cx='200' cy='106' r='24' fill='none' stroke='%236d8dff' stroke-width='3.5' opacity='0.7'/%3E"
        "%3Cpath d='M162 172l30-32 24 24 18-18 28 26z' fill='%236d8dff' opacity='0.55'/%3E%3C/svg%3E"
    )

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/admin"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
        elif request.path.startswith("/static/") and request.args.get("v"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"

        if (
            response.status_code == 200
            and "Content-Encoding" not in response.headers
            and "gzip" in (request.headers.get("Accept-Encoding") or "").lower()
            and response.mimetype in ("text/html", "text/css", "application/javascript", "text/javascript", "application/json", "image/svg+xml")
        ):
            response.direct_passthrough = False
            raw_data = response.get_data()
            if len(raw_data) >= 1024:
                compressed = gzip.compress(raw_data, compresslevel=5)
                if len(compressed) < len(raw_data):
                    response.set_data(compressed)
                    response.headers["Content-Encoding"] = "gzip"
                    response.headers["Content-Length"] = str(len(compressed))
                    response.headers.add("Vary", "Accept-Encoding")
        return response

    should_prewarm = (
        not app.config.get("TESTING")
        and sheets_client.is_cms_configured()
        and (not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true")
    )
    if should_prewarm:
        threading.Thread(
            target=_prewarm_public_cms,
            args=(app,),
            daemon=True,
        ).start()

    return app


def warm_cms_batch(app_obj: Flask, force_refresh: bool = False) -> None:
    """Warm all CMS tabs using a single Google Sheets values:batchGet API request."""
    with app_obj.app_context():
        ext = app_obj.extensions
        sheets = ext["sheets_client"]
        if not sheets.is_cms_configured():
            return

        lock = ext.get("cms_refresh_lock") or threading.Lock()
        services = (
            ext["profile_service"],
            ext["settings_service"],
            ext["project_service"],
            ext["skills_service"],
            ext["experience_service"],
            ext["education_service"],
            ext["services_cms_service"],
            ext["ongoing_projects_service"],
            ext["reels_service"],
            ext["content_pages_service"],
        )

        with lock:
            if force_refresh:
                for svc in services:
                    ext["cache_service"].invalidate(svc.cache_key if hasattr(svc, "cache_key") else svc.CACHE_KEY)

            cold = [svc for svc in services if svc.get_cached_only() is None]
            if not cold:
                return

            try:
                if hasattr(sheets, "get_batch_records"):
                    batch_map = sheets.get_batch_records([svc.worksheet_name for svc in cold])
                    for svc in cold:
                        svc.ingest_raw_rows(batch_map.get(svc.worksheet_name, []))
                else:
                    for svc in cold:
                        if hasattr(svc, "get_public"):
                            svc.get_public()
                        else:
                            svc.list_public()
            except Exception as exc:
                logging.getLogger(__name__).debug("Batch CMS warm failed: %s", exc)


def trigger_background_warm(app_obj: Flask) -> None:
    """Refresh stale CMS caches in background without blocking the active HTTP request."""
    if app_obj.config.get("TESTING"):
        return
    ext = app_obj.extensions
    if ext.get("cms_bg_refreshing") or not ext["sheets_client"].is_cms_configured():
        return
    ext["cms_bg_refreshing"] = True

    def _run():
        try:
            warm_cms_batch(app_obj, force_refresh=False)
        finally:
            ext["cms_bg_refreshing"] = False

    threading.Thread(target=_run, daemon=True).start()


def _prewarm_public_cms(app_obj: Flask) -> None:
    """Pre-warm all public CMS tabs on server startup in one batch Sheets API call."""
    warm_cms_batch(app_obj, force_refresh=False)


app = create_app()


if __name__ == "__main__":
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    port = int(os.environ.get("FLASK_PORT", 5000))
    app.run(host=host, port=port, debug=app.config["DEBUG"])
