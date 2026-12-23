"""Public portfolio routes preserving existing ShubCodeX features."""

from __future__ import annotations

from datetime import datetime
import logging
import re
import threading
from typing import Any, cast
from flask import Blueprint, Response, abort, current_app, jsonify, render_template, request, send_from_directory, session
import requests  # pyrefly: ignore[untyped-import]

from models.schemas import CONTACTS_HEADERS, PROJECT_CATEGORIES, VISITORS_HEADERS, parse_project_video
from services.email_service import EmailService
from services.google_sheets import SheetsServiceError

logger = logging.getLogger(__name__)

public_bp = Blueprint("public", __name__)


def _get_geo_info(ip: str) -> tuple[str, str]:
    if not ip or ip in ("127.0.0.1", "::1"):
        return "-", "-"
    try:
        res = requests.get(f"https://ipinfo.io/{ip}/json", timeout=3)
        data = res.json()
        return data.get("city", "-"), data.get("country", "-")
    except Exception:
        return "-", "-"


def _write_visit_sync(app_obj, today: str) -> None:
    with app_obj.app_context():
        sheets = app_obj.extensions["sheets_client"]
        visitors_ws = app_obj.config.get("VISITORS_WORKSHEET", "Visitors")
        try:
            sheet = sheets.ensure_worksheet(visitors_ws, VISITORS_HEADERS)
            rows = sheet.get_all_values()
            headers = rows[0] if rows else []
            all_rows = [dict(zip(headers, row)) for row in rows[1:] if len(row) == len(headers)]

            found = False
            for idx, row in enumerate(all_rows, start=2):
                if row.get("Date") == today:
                    count = int(row.get("Views", 0) or 0) + 1
                    sheet.update_cell(idx, 2, count)
                    found = True
                    break

            if not found:
                sheet.append_row([today, 1])

            app_obj.extensions["cache_service"].invalidate("analytics:visitors")
        except (SheetsServiceError, Exception) as exc:
            logger.warning("Visitor tracking skipped (Sheets unavailable): %s", exc)


def _log_visit_to_sheet() -> None:
    today = datetime.now().strftime("%Y-%m-%d")
    if session.get("visit_logged") == today:
        return

    session["visit_logged"] = today
    sheets = current_app.extensions["sheets_client"]
    if not sheets.is_cms_configured():
        return

    app_obj = cast(Any, current_app)._get_current_object()
    if app_obj.config.get("TESTING"):
        _write_visit_sync(app_obj, today)
        return

    threading.Thread(
        target=_write_visit_sync,
        args=(app_obj, today),
        daemon=True,
    ).start()


def _save_contact_to_sheet(
    name: str,
    email: str,
    service: str,
    mobile: str,
    message: str,
    ip: str,
    city: str,
    country: str,
    email_sent: bool,
) -> tuple[bool, str]:
    sheets = current_app.extensions["sheets_client"]
    if not sheets.is_cms_configured():
        return False, "Google Sheets CMS is not configured."

    contacts_ws = current_app.config.get("CONTACTS_WORKSHEET", "Contacts")
    try:
        sheet = sheets.ensure_worksheet(contacts_ws, CONTACTS_HEADERS)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sheet.append_row(
            [
                timestamp,
                name,
                email,
                service,
                mobile,
                message,
                ip,
                city,
                country,
                "Yes" if email_sent else "No",
                "New",
            ]
        )
        current_app.extensions["cache_service"].invalidate("analytics:requests")
        return True, ""
    except (SheetsServiceError, Exception) as exc:
        logger.error("Failed saving contact to Google Sheets: %s", exc)
        return False, str(exc)


def _public_cms_context() -> dict:
    """Build instant public page context using memory cache + warm disk snapshot + background batch sync."""
    from app import trigger_background_warm

    ext = current_app.extensions
    app_obj = cast(Any, current_app)._get_current_object()
    is_testing = bool(current_app.config.get("TESTING"))
    sheets_configured = ext["sheets_client"].is_cms_configured()
    cache = ext["cache_service"]
    snapshot_used = False

    profile_cached = ext["profile_service"].get_cached_only()
    profile_stale = False
    if profile_cached is None and sheets_configured:
        profile_stale = True
        snapshot_profile = cache.load_public_snapshot("cms:profile")
        if snapshot_profile is not None and snapshot_profile.get("full_name"):
            profile_cached = snapshot_profile
            snapshot_used = True
        else:
            fetched_profile, err = ext["profile_service"].get()
            if err is None and fetched_profile.get("full_name"):
                profile_cached = fetched_profile
                profile_stale = False
            elif fetched_profile.get("full_name"):
                profile_cached = fetched_profile

    def _cached_or_snapshot(service, snapshot_key: str):
        nonlocal snapshot_used
        val = service.get_cached_only()
        if val is None and sheets_configured and not is_testing:
            snap = cache.load_public_snapshot(snapshot_key)
            if snap is not None:
                snapshot_used = True
                return snap
        return val

    skills_cached = _cached_or_snapshot(ext["skills_service"], "cms:skills")
    exp_cached = _cached_or_snapshot(ext["experience_service"], "cms:experience")
    edu_cached = _cached_or_snapshot(ext["education_service"], "cms:education")
    srv_cached = _cached_or_snapshot(ext["services_cms_service"], "cms:services")
    ong_cached = _cached_or_snapshot(ext["ongoing_projects_service"], "cms:ongoing")
    reels_cached = _cached_or_snapshot(ext["reels_service"], "cms:reels")
    proj_cached = _cached_or_snapshot(ext["project_service"], ext["project_service"].CACHE_KEY)

    settings_cached = ext["settings_service"].get_cached_only()
    settings_stale = False
    if settings_cached is None and sheets_configured:
        settings_stale = True
        snapshot_settings = cache.load_public_snapshot("cms:settings")
        if snapshot_settings is not None:
            settings_cached = snapshot_settings
            snapshot_used = True

    cold_sections = {
        "profile": sheets_configured and profile_cached is None,
        "skills": sheets_configured and skills_cached is None,
        "experience": sheets_configured and exp_cached is None,
        "education": sheets_configured and edu_cached is None,
        "services": sheets_configured and srv_cached is None,
        "ongoing_projects": sheets_configured and ong_cached is None,
        "reels": sheets_configured and reels_cached is None,
        "settings": sheets_configured and settings_cached is None,
        "projects": sheets_configured and proj_cached is None,
    }
    needs_hydration = any(
        cold_sections[k] for k in ("profile", "skills", "experience", "education", "services", "ongoing_projects", "settings")
    )

    if sheets_configured and (snapshot_used or profile_stale or settings_stale):
        trigger_background_warm(app_obj)

    profile = profile_cached if profile_cached is not None else ext["profile_service"].default_data
    skills = ext["skills_service"]._filter_public(skills_cached) if skills_cached is not None else []
    experience = ext["experience_service"]._filter_public(exp_cached) if exp_cached is not None else []
    education = ext["education_service"]._filter_public(edu_cached) if edu_cached is not None else []
    services = ext["services_cms_service"]._filter_public(srv_cached) if srv_cached is not None else []
    ongoing_projects = ext["ongoing_projects_service"]._filter_public(ong_cached) if ong_cached is not None else []
    reels = ext["reels_service"]._filter_public(reels_cached) if reels_cached is not None else []
    settings = settings_cached if settings_cached is not None else ext["settings_service"].default_data

    project_service = ext["project_service"]
    if proj_cached is not None:
        from models.schemas import project_to_public_dict
        published_proj = [
            p if "status" not in p else project_to_public_dict(p)
            for p in proj_cached
            if p.get("status", "published") == "published"
        ]
        ssr_projects = project_service.filter_and_sort_public(published_proj)
        ssr_featured_projects = project_service.filter_and_sort_public(published_proj, featured_only=True)
    else:
        ssr_projects = []
        ssr_featured_projects = []

    about_raw = profile.get("about_description", "")
    about_paragraphs = [p.strip() for p in about_raw.split("\n\n") if p.strip()]
    if not about_paragraphs and about_raw.strip():
        about_paragraphs = [p.strip() for p in about_raw.splitlines() if p.strip()]

    return {
        "profile": profile,
        "about_paragraphs": about_paragraphs,
        "skills": skills,
        "experience": experience,
        "education": education,
        "services": services,
        "ongoing_projects": ongoing_projects,
        "reels": reels,
        "settings": settings,
        "projects": ssr_projects,
        "featured_projects": ssr_featured_projects,
        "project_categories": PROJECT_CATEGORIES,
        "cold_sections": cold_sections,
        "needs_hydration": needs_hydration,
    }


@public_bp.route("/favicon.ico")
def favicon():
    import os

    images_dir = os.path.join(current_app.static_folder or "", "images")
    resp = send_from_directory(images_dir, "favicon.ico", mimetype="image/vnd.microsoft.icon")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@public_bp.route("/")
def index():
    _log_visit_to_sheet()
    ctx = _public_cms_context()
    if ctx["settings"].get("maintenance_mode") and not current_app.extensions["auth_service"].is_authenticated():
        return render_template("maintenance.html", **ctx), 503
    return render_template("index.html", **ctx)


@public_bp.route("/projects")
def projects():
    ctx = _public_cms_context()
    if ctx["settings"].get("maintenance_mode") and not current_app.extensions["auth_service"].is_authenticated():
        return render_template("maintenance.html", **ctx), 503
    return render_template("projects.html", **ctx)


@public_bp.route("/reels")
@public_bp.route("/ai-bytes")
def reels():
    ctx = _public_cms_context()
    if ctx["settings"].get("maintenance_mode") and not current_app.extensions["auth_service"].is_authenticated():
        return render_template("maintenance.html", **ctx), 503
    seen_topics = set()
    reel_topics = []
    for item in ctx.get("reels") or []:
        t = str(item.get("topic") or "AI Education").strip()
        if t and t.lower() not in seen_topics:
            seen_topics.add(t.lower())
            reel_topics.append(t)
    return render_template("reels.html", reel_topics=reel_topics, **ctx)


@public_bp.route("/projects/<slug_or_id>")
def project_detail(slug_or_id: str):
    ctx = _public_cms_context()
    if ctx["settings"].get("maintenance_mode") and not current_app.extensions["auth_service"].is_authenticated():
        return render_template("maintenance.html", **ctx), 503

    project_service = current_app.extensions["project_service"]
    project = None
    all_public = None
    if (
        not current_app.config.get("TESTING")
        and current_app.extensions["sheets_client"].is_cms_configured()
        and project_service.get_cached_only() is None
    ):
        snapshot_projects = current_app.extensions["cache_service"].load_public_snapshot("cms:projects")
        if isinstance(snapshot_projects, list) and snapshot_projects:
            from app import trigger_background_warm
            from models.schemas import slugify

            target_slug = slugify(slug_or_id)
            snap_match = next(
                (p for p in snapshot_projects if p.get("slug") == target_slug or str(p.get("id")) == slug_or_id),
                None,
            )
            if snap_match is not None:
                project = snap_match
                all_public = snapshot_projects
                trigger_background_warm(cast(Any, current_app)._get_current_object())

    if project is None:
        project = project_service.get_public_by_slug(slug_or_id)
    category_map = dict(PROJECT_CATEGORIES)

    if not project:
        return (
            render_template(
                "project_detail.html",
                project=None,
                video_embed=None,
                shorts_embed=None,
                full_paragraphs=[],
                category_map=category_map,
                related_projects=[],
                **ctx,
            ),
            404,
        )

    full_raw = str(project.get("full_description") or project.get("short_description") or "").strip()
    full_paragraphs = [p.strip() for p in re.split(r"\n\s*\n", full_raw) if p.strip()]
    if not full_paragraphs and full_raw:
        full_paragraphs = [p.strip() for p in full_raw.splitlines() if p.strip()]

    raw_video_url = str(project.get("video_url", "")).strip()
    raw_shorts_url = str(project.get("shorts_url", "")).strip()
    video_embed = parse_project_video(raw_video_url, mode="video")
    shorts_embed = parse_project_video(raw_shorts_url, mode="shorts")
    if video_embed and video_embed.get("kind") == "shorts" and not shorts_embed:
        shorts_embed = video_embed
        video_embed = None

    if all_public is None:
        all_public, _ = project_service.list_public()
    current_cats = set(project.get("categories", []) or ([project.get("category")] if project.get("category") else []))
    candidates = [p for p in all_public if str(p.get("id")) != str(project.get("id"))]
    candidates.sort(
        key=lambda p: (
            0 if current_cats.intersection(set(p.get("categories", []) or [p.get("category")])) else 1,
            not bool(p.get("pinned")),
            int(p.get("sort_order", 100)),
        )
    )
    related_projects = candidates[:3]

    return render_template(
        "project_detail.html",
        project=project,
        video_embed=video_embed,
        shorts_embed=shorts_embed,
        full_paragraphs=full_paragraphs,
        category_map=category_map,
        related_projects=related_projects,
        **ctx,
    )


@public_bp.route("/contact", methods=["POST"])
def contact():
    name = (request.form.get("name") or "").strip()
    email = (request.form.get("email") or "").strip()
    service = (request.form.get("service") or "").strip()
    message = (request.form.get("message") or "").strip()
    mobile_number = (request.form.get("mobileNumber") or "").strip()

    if not name or not email or not service or not message:
        return jsonify({"status": "error", "message": "Please fill in all required fields."}), 400

    ip = request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or (request.remote_addr or "")
    city, country = _get_geo_info(ip)

    email_ok = False
    email_msg = ""
    try:
        email_ok, email_msg = EmailService.send_contact_notifications(
            name=name,
            email=email,
            service=service,
            mobile=mobile_number,
            message=message,
            city=city,
            country=country,
        )
    except Exception as exc:
        logger.warning("Contact notification raised unexpected error: %s", exc)
        email_ok = False
        email_msg = str(exc)

    sheet_ok, sheet_err = _save_contact_to_sheet(
        name=name,
        email=email,
        service=service,
        mobile=mobile_number,
        message=message,
        ip=ip,
        city=city,
        country=country,
        email_sent=email_ok,
    )

    if not sheet_ok and not email_ok:
        return (
            jsonify(
                {
                    "status": "error",
                    "message": f"Failed to save form data or send email: {sheet_err or email_msg}",
                }
            ),
            500,
        )

    return jsonify(
        {
            "status": "success",
            "message": "Thank you for reaching out. I will get back to you soon.",
            "sheet_saved": sheet_ok,
            "email_sent": email_ok,
            "data": {
                "name": name,
                "email": email,
                "service": service,
                "message": message,
                "mobileNumber": mobile_number,
            },
        }
    )


@public_bp.route("/send-daily-summary")
def send_daily_summary():
    try:
        sheets = current_app.extensions["sheets_client"]
        if not sheets.is_cms_configured():
            return "Google Sheets CMS is not configured.", 503

        visitors_ws = sheets.ensure_worksheet(
            current_app.config.get("VISITORS_WORKSHEET", "Visitors"), VISITORS_HEADERS
        )
        contacts_ws = sheets.ensure_worksheet(
            current_app.config.get("CONTACTS_WORKSHEET", "Contacts"), CONTACTS_HEADERS
        )
        today = datetime.now().strftime("%Y-%m-%d")

        visit_count = 0
        for row in visitors_ws.get_all_values()[1:]:
            if row and row[0].strip() == today:
                try:
                    visit_count += int(float(row[1] or 0))
                except (IndexError, ValueError):
                    pass

        contact_count = sum(1 for row in contacts_ws.get_all_values()[1:] if row and today in row[0])

        configured, reason = EmailService.is_configured()
        if not configured and not current_app.config.get("MAIL_SUPPRESS_SEND"):
            return reason, 503

        body = (
            f"Daily Portfolio Summary - {today}\n\n"
            f"Visitors Today: {visit_count}\n"
            f"Contact Submissions Today: {contact_count}\n\n"
            "Open your Admin Dashboard or Google Sheet for details.\n"
        )
        recipient = str(current_app.config.get("MAIL_USERNAME") or current_app.config.get("ADMIN_EMAIL") or "").strip()
        ok, send_err = EmailService.send_single_email(
            subject=f"Daily Summary - {today}",
            recipients=[recipient],
            body=body,
        )
        if not ok:
            return f"Error sending summary: {send_err}", 502
        return "Summary email sent."
    except Exception as exc:
        return f"Error sending summary: {exc}", 500


@public_bp.route("/media/reel-thumb/<reel_id>")
def reel_thumbnail_proxy(reel_id: str):
    """Safely serve a published reel's thumbnail (prevents Instagram CDN cross-origin blocking)."""
    reels = current_app.extensions["reels_service"].list_public()
    match = next((r for r in reels if str(r.get("id", "")) == str(reel_id)), None)
    if not match or not match.get("thumbnail_url"):
        abort(404)

    thumb_url = str(match["thumbnail_url"]).strip()
    if not thumb_url.startswith(("http://", "https://")):
        abort(404)

    cache = current_app.extensions["cache_service"]
    cache_key = f"reel_thumb:{reel_id}"
    cached = cache.get(cache_key)
    if isinstance(cached, dict) and cached.get("body"):
        resp = Response(cached["body"], status=200, mimetype=cached.get("ctype") or "image/jpeg")
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    try:
        req_headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        if "instagram" in thumb_url.lower() or "cdninstagram" in thumb_url.lower() or "fbcdn" in thumb_url.lower():
            req_headers["Referer"] = "https://www.instagram.com/"
        upstream = requests.get(
            thumb_url,
            headers=req_headers,
            timeout=8,
        )
        ctype = (upstream.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip().lower()
        if not upstream.ok or not ctype.startswith("image/") or len(upstream.content) > 5 * 1024 * 1024:
            abort(404)
        cache.set(cache_key, {"body": upstream.content, "ctype": ctype})
        resp = Response(upstream.content, status=200, mimetype=ctype)
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp
    except requests.RequestException:
        abort(404)


@public_bp.route("/content/<slug>")
def view_content_page(slug: str):
    """Serve an uploaded HTML content page directly when a shared link is opened."""
    resolved = current_app.extensions["content_pages_service"].resolve_public_html(slug)
    if not resolved:
        abort(404)
    _, html_text = resolved
    resp = Response(html_text, status=200, mimetype="text/html; charset=utf-8")
    resp.headers["Cache-Control"] = "public, max-age=120"
    return resp
