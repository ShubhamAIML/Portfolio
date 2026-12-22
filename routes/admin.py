"""Admin panel and CMS API routes (all protected server-side)."""

from __future__ import annotations

import logging
from typing import Any, cast
from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from models.schemas import PROJECT_CATEGORIES, SKILL_CATEGORIES, normalize_url, parse_bool
from services.auth_service import (
    admin_required,
    api_admin_required,
    csrf_protected,
    format_session_timestamp,
    verify_csrf_token,
)
from services.content_pages_service import infer_content_storage_provider
from services.email_service import EmailService
from services.gemini_project_service import GeminiServiceError
from services.google_sheets import SheetsServiceError
from services.reels_service import fetch_instagram_reel_metadata

logger = logging.getLogger(__name__)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _safe_next_url(target: str) -> str:
    cleaned = (target or "").strip()
    if cleaned.startswith("/admin") and not cleaned.startswith("//"):
        return cleaned
    return url_for("admin.dashboard")


def _json_error(message: str, status: int = 400):
    return jsonify({"status": "error", "message": message}), status


@admin_bp.app_errorhandler(500)
def handle_admin_api_500(error):
    if request.path.startswith("/admin/api/"):
        logger.exception("Unhandled error in admin API (%s): %s", request.path, error)
        return _json_error("An unexpected server error occurred. Please check server logs and try again.", 500)
    return ("Internal Server Error", 500)


# ---------- AUTH ROUTES ----------

@admin_bp.route("", methods=["GET", "POST"])
@admin_bp.route("/", methods=["GET", "POST"])
def login():
    auth_service = current_app.extensions["auth_service"]
    if request.method == "GET":
        if auth_service.is_authenticated():
            return redirect(url_for("admin.dashboard"))
        return render_template(
            "admin/login.html",
            admin_email=auth_service.admin_email,
            auth_configured=auth_service.is_configured,
            next_url=request.args.get("next", ""),
        )

    # POST login
    if not verify_csrf_token():
        if request.is_json:
            return _json_error("Invalid or missing CSRF token. Refresh the page and try again.", 403)
        return (
            render_template(
                "admin/login.html",
                error="Security token expired. Please refresh and try again.",
                admin_email=auth_service.admin_email,
                auth_configured=auth_service.is_configured,
            ),
            403,
        )

    data = (request.get_json(silent=True) or {}) if request.is_json else request.form
    email = (data.get("email") or "").strip()
    password = data.get("password") or ""
    remember = parse_bool(data.get("remember", False))
    next_url = _safe_next_url(data.get("next", ""))

    ok, error_msg, status_code = auth_service.verify_credentials(email, password)
    if not ok:
        if request.is_json:
            return _json_error(error_msg or "Invalid credentials.", status_code)
        return (
            render_template(
                "admin/login.html",
                error=error_msg,
                entered_email=email,
                admin_email=auth_service.admin_email,
                auth_configured=auth_service.is_configured,
                next_url=next_url,
            ),
            status_code,
        )

    auth_service.login_user(remember=remember)
    if request.is_json:
        return jsonify({"status": "success", "redirect": next_url})
    return redirect(next_url)


@admin_bp.route("/logout", methods=["POST"])
@csrf_protected
def logout():
    auth_service = current_app.extensions["auth_service"]
    auth_service.logout_user()
    if request.is_json:
        return jsonify({"status": "success", "redirect": url_for("admin.login")})
    flash("You have been signed out securely.", "info")
    return redirect(url_for("admin.login"))


# ---------- DASHBOARD PAGES ----------

@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    ext = current_app.extensions
    return render_template(
        "admin/dashboard.html",
        active_nav="overview",
        sheets_configured=ext["sheets_client"].is_cms_configured(),
        cloudinary_configured=ext["image_service"].has_external_storage,
        service_account_email=ext["sheets_client"].get_service_account_email(),
        login_at=format_session_timestamp(session.get("admin_login_at", 0)),
    )


@admin_bp.route("/api/dashboard/projects", methods=["GET"])
@api_admin_required
def api_dashboard_projects():
    ext = current_app.extensions
    force = parse_bool(request.args.get("refresh", False))
    if force:
        ext["cache_service"].invalidate("cms:projects")
    stats = ext["project_service"].get_stats()
    projects, warning = ext["project_service"].list_all()
    sheets_status = ext["sheets_client"].test_connection()
    return jsonify(
        {
            "status": "success",
            "stats": stats,
            "recent_projects": projects[:6],
            "sheets_status": sheets_status,
            "warning": warning,
        }
    )


@admin_bp.route("/api/dashboard/visitors", methods=["GET"])
@api_admin_required
def api_dashboard_visitors():
    force = parse_bool(request.args.get("refresh", False))
    visitor_stats = current_app.extensions["analytics_service"].get_visitor_stats(force_refresh=force)
    return jsonify({"status": "success", "visitor_stats": visitor_stats})


@admin_bp.route("/api/dashboard/requests", methods=["GET"])
@api_admin_required
def api_dashboard_requests():
    force = parse_bool(request.args.get("refresh", False))
    limit = max(1, min(50, int(request.args.get("limit", 5) or 5)))
    req_data = current_app.extensions["analytics_service"].get_service_requests(force_refresh=force)
    return jsonify(
        {
            "status": "success",
            "total_count": req_data["total_count"],
            "today_count": req_data["today_count"],
            "new_count": req_data["new_count"],
            "recent_requests": req_data["requests"][:limit],
            "error": req_data.get("error"),
        }
    )


@admin_bp.route("/projects")
@admin_required
def projects_page():
    ext = current_app.extensions
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "all").strip()
    status = request.args.get("status", "all").strip()
    sort_by = request.args.get("sort", "order").strip()
    force_refresh = parse_bool(request.args.get("refresh", False))

    cached_projects = None if force_refresh else ext["project_service"].get_cached_only()
    needs_hydration = cached_projects is None
    if cached_projects is not None:
        projects = ext["project_service"].filter_projects(
            cached_projects,
            search=search,
            category=category,
            status=status,
            sort_by=sort_by,
        )
        stats = ext["project_service"].get_stats_from(cached_projects)
    else:
        projects = []
        stats = {
            "total": 0,
            "published": 0,
            "draft": 0,
            "archived": 0,
            "featured": 0,
            "pinned": 0,
            "last_updated": "Loading...",
            "warning": None,
        }
    return render_template(
        "admin/projects.html",
        active_nav="projects",
        projects=projects,
        stats=stats,
        categories=PROJECT_CATEGORIES,
        filters={"q": search, "category": category, "status": status, "sort": sort_by},
        warning=None,
        needs_hydration=needs_hydration,
        sheets_configured=ext["sheets_client"].is_cms_configured(),
        cloudinary_configured=ext["image_service"].has_external_storage,
    )


@admin_bp.route("/projects/new")
@admin_required
def project_new_page():
    return render_template(
        "admin/project_form.html",
        active_nav="projects",
        mode="create",
        project={
            "id": "",
            "title": "",
            "slug": "",
            "short_description": "",
            "full_description": "",
            "category": "machine-learning",
            "categories": ["machine-learning"],
            "technologies": [],
            "thumbnail_url": "",
            "screenshots": [],
            "image_alt": "",
            "video_url": "",
            "shorts_url": "",
            "github_url": "",
            "live_url": "",
            "docs_url": "",
            "demo_url": "",
            "status": "draft",
            "featured": False,
            "pinned": False,
            "sort_order": 1,
            "problem_statement": "",
            "objective": "",
            "contribution": "",
            "architecture_overview": "",
            "dataset_info": "",
            "algorithms_models": "",
            "evaluation_metrics": "",
            "challenges": "",
            "solutions": "",
            "key_learnings": "",
            "future_improvements": "",
        },
        categories=PROJECT_CATEGORIES,
        sheets_configured=current_app.extensions["sheets_client"].is_cms_configured(),
        has_external_storage=current_app.extensions["image_service"].has_external_storage,
        has_gemini_ai=current_app.extensions["gemini_project_service"].is_configured,
        gemini_model=current_app.extensions["gemini_project_service"].model,
    )


@admin_bp.route("/projects/<project_id>/edit")
@admin_required
def project_edit_page(project_id: str):
    project = current_app.extensions["project_service"].get_by_id(project_id)
    if not project:
        flash(f"Project '{project_id}' was not found.", "error")
        return redirect(url_for("admin.projects_page"))
    return render_template(
        "admin/project_form.html",
        active_nav="projects",
        mode="edit",
        project=project,
        categories=PROJECT_CATEGORIES,
        sheets_configured=current_app.extensions["sheets_client"].is_cms_configured(),
        has_external_storage=current_app.extensions["image_service"].has_external_storage,
        has_gemini_ai=current_app.extensions["gemini_project_service"].is_configured,
        gemini_model=current_app.extensions["gemini_project_service"].model,
    )


@admin_bp.route("/projects/<project_id>/preview")
@admin_required
def project_preview_page(project_id: str):
    project = current_app.extensions["project_service"].get_by_id(project_id)
    if not project:
        flash(f"Project '{project_id}' was not found.", "error")
        return redirect(url_for("admin.projects_page"))
    return render_template(
        "admin/project_preview.html",
        active_nav="projects",
        project=project,
    )


@admin_bp.route("/ongoing")
@admin_required
def ongoing_page():
    force_refresh = parse_bool(request.args.get("refresh", False))
    items = None if force_refresh else current_app.extensions["ongoing_projects_service"].get_cached_only()
    return render_template(
        "admin/ongoing.html",
        active_nav="ongoing",
        items=items or [],
        needs_hydration=items is None,
        warning=None,
    )


@admin_bp.route("/profile")
@admin_required
def profile_page():
    ext = current_app.extensions
    force_refresh = parse_bool(request.args.get("refresh", False))
    profile = None if force_refresh else ext["profile_service"].get_cached_only()
    return render_template(
        "admin/profile.html",
        active_nav="profile",
        profile=profile or ext["profile_service"].default_data,
        needs_hydration=profile is None,
        warning=None,
        has_external_storage=ext["image_service"].has_external_storage,
    )


@admin_bp.route("/skills")
@admin_required
def skills_page():
    force_refresh = parse_bool(request.args.get("refresh", False))
    skills = None if force_refresh else current_app.extensions["skills_service"].get_cached_only()
    return render_template(
        "admin/skills.html",
        active_nav="skills",
        skills=skills or [],
        skill_categories=SKILL_CATEGORIES,
        needs_hydration=skills is None,
        warning=None,
    )


@admin_bp.route("/experience")
@admin_required
def experience_page():
    force_refresh = parse_bool(request.args.get("refresh", False))
    items = None if force_refresh else current_app.extensions["experience_service"].get_cached_only()
    return render_template(
        "admin/experience.html",
        active_nav="experience",
        items=items or [],
        needs_hydration=items is None,
        warning=None,
    )


@admin_bp.route("/education")
@admin_required
def education_page():
    force_refresh = parse_bool(request.args.get("refresh", False))
    items = None if force_refresh else current_app.extensions["education_service"].get_cached_only()
    return render_template(
        "admin/education.html",
        active_nav="education",
        items=items or [],
        needs_hydration=items is None,
        warning=None,
    )


@admin_bp.route("/services")
@admin_required
def services_page():
    force_refresh = parse_bool(request.args.get("refresh", False))
    items = None if force_refresh else current_app.extensions["services_cms_service"].get_cached_only()
    return render_template(
        "admin/services.html",
        active_nav="services",
        items=items or [],
        needs_hydration=items is None,
        warning=None,
    )


@admin_bp.route("/requests")
@admin_required
def requests_page():
    ext = current_app.extensions
    search = request.args.get("q", "").strip()
    service_filter = request.args.get("service", "all").strip()
    status_filter = request.args.get("status", "all").strip()
    force_refresh = parse_bool(request.args.get("refresh", False))

    cached_data = (
        None
        if force_refresh
        else ext["analytics_service"].get_cached_requests(
            search=search,
            service_filter=service_filter,
            status_filter=status_filter,
        )
    )
    needs_hydration = cached_data is None
    data = cached_data or {
        "requests": [],
        "total_count": 0,
        "today_count": 0,
        "service_inquiry_count": 0,
        "new_count": 0,
        "services_present": [],
        "error": None,
    }
    return render_template(
        "admin/requests.html",
        active_nav="requests",
        data=data,
        filters={"q": search, "service": service_filter, "status": status_filter},
        needs_hydration=needs_hydration,
        warning=data.get("error"),
    )


@admin_bp.route("/settings")
@admin_required
def settings_page():
    ext = current_app.extensions
    force_refresh = parse_bool(request.args.get("refresh", False))
    settings = None if force_refresh else ext["settings_service"].get_cached_only()
    sheets_status = ext["sheets_client"].test_connection() if not ext["sheets_client"].is_cms_configured() else None
    email_ok, email_status_msg = EmailService.is_configured()
    return render_template(
        "admin/settings.html",
        active_nav="settings",
        settings=settings or ext["settings_service"].default_data,
        sheets_status=sheets_status,
        needs_hydration=(settings is None or sheets_status is None),
        warning=None,
        cache_keys=ext["cache_service"].keys(),
        admin_email=ext["auth_service"].admin_email,
        has_external_storage=ext["image_service"].has_external_storage,
        cloudinary_cloud_name=ext["image_service"].cloud_name,
        has_gemini_ai=ext["gemini_project_service"].is_configured,
        gemini_model=ext["gemini_project_service"].model,
        email_configured=email_ok,
        email_status_msg=email_status_msg,
    )


@admin_bp.route("/media")
@admin_required
def media_page():
    ext = current_app.extensions
    projects = ext["project_service"].get_cached_only()
    if projects is None and not ext["sheets_client"].is_cms_configured():
        projects = ext["project_service"].default_data
    return render_template(
        "admin/media.html",
        active_nav="media",
        has_external_storage=ext["image_service"].has_external_storage,
        cloudinary_cloud_name=ext["image_service"].cloud_name,
        projects=projects or [],
    )


# ---------- ADMIN JSON APIS ----------

@admin_bp.route("/api/projects", methods=["GET"])
@api_admin_required
def api_list_projects():
    ext = current_app.extensions
    force = parse_bool(request.args.get("refresh", False))
    all_projects, warning = ext["project_service"].list_all(force_refresh=force)
    projects = ext["project_service"].filter_projects(
        all_projects,
        search=request.args.get("q", ""),
        category=request.args.get("category", "all"),
        status=request.args.get("status", "all"),
        sort_by=request.args.get("sort", "order"),
    )
    stats = ext["project_service"].get_stats_from(all_projects, warning=warning)
    return jsonify({"status": "success", "projects": projects, "stats": stats, "warning": warning})


@admin_bp.route("/api/projects", methods=["POST"])
@api_admin_required
@csrf_protected
def api_create_project():
    payload = request.get_json(silent=True) or {}
    try:
        created = current_app.extensions["project_service"].create(payload)
        return jsonify({"status": "success", "message": "Project saved successfully.", "project": created}), 201
    except (ValueError, SheetsServiceError) as exc:
        if isinstance(exc, ValueError):
            logger.warning("Project create validation error: %s", exc)
        return _json_error(str(exc), 400 if isinstance(exc, ValueError) else 503)


@admin_bp.route("/api/projects/<project_id>", methods=["PUT", "PATCH"])
@api_admin_required
@csrf_protected
def api_update_project(project_id: str):
    payload = request.get_json(silent=True) or {}
    try:
        updated = current_app.extensions["project_service"].update(project_id, payload)
        return jsonify({"status": "success", "message": "Project updated successfully.", "project": updated})
    except LookupError as exc:
        return _json_error(str(exc), 404)
    except (ValueError, SheetsServiceError) as exc:
        if isinstance(exc, ValueError):
            logger.warning("Project update validation error on %s: %s", project_id, exc)
        return _json_error(str(exc), 400 if isinstance(exc, ValueError) else 503)


@admin_bp.route("/api/projects/<project_id>/archive", methods=["POST"])
@api_admin_required
@csrf_protected
def api_archive_project(project_id: str):
    try:
        archived = current_app.extensions["project_service"].archive(project_id)
        return jsonify({"status": "success", "message": "Project archived.", "project": archived})
    except LookupError as exc:
        return _json_error(str(exc), 404)
    except SheetsServiceError as exc:
        return _json_error(str(exc), 503)


@admin_bp.route("/api/projects/<project_id>/restore", methods=["POST"])
@api_admin_required
@csrf_protected
def api_restore_project(project_id: str):
    payload = request.get_json(silent=True) or {}
    target_status = str(payload.get("status", "draft")).strip().lower()
    try:
        restored = current_app.extensions["project_service"].restore(project_id, target_status=target_status)
        return jsonify({"status": "success", "message": "Project restored.", "project": restored})
    except LookupError as exc:
        return _json_error(str(exc), 404)
    except SheetsServiceError as exc:
        return _json_error(str(exc), 503)


@admin_bp.route("/api/projects/<project_id>", methods=["DELETE"])
@admin_bp.route("/api/projects/<project_id>/delete", methods=["POST"])
@api_admin_required
@csrf_protected
def api_delete_project(project_id: str):
    try:
        deleted = current_app.extensions["project_service"].delete(project_id)
        return jsonify({"status": "success", "message": "Project permanently deleted.", "project": deleted})
    except LookupError as exc:
        return _json_error(str(exc), 404)
    except SheetsServiceError as exc:
        return _json_error(str(exc), 503)


@admin_bp.route("/api/projects/reorder", methods=["POST"])
@api_admin_required
@csrf_protected
def api_reorder_projects():
    payload = request.get_json(silent=True) or {}
    ordered_ids = payload.get("ordered_ids")
    if not isinstance(ordered_ids, list) or not ordered_ids:
        return _json_error("ordered_ids must be a non-empty list.", 400)
    try:
        updated = current_app.extensions["project_service"].update_order([str(x) for x in ordered_ids])
        return jsonify({"status": "success", "message": "Display order saved.", "projects": updated})
    except SheetsServiceError as exc:
        return _json_error(str(exc), 503)


@admin_bp.route("/api/projects/sync-sheet", methods=["POST"])
@api_admin_required
@csrf_protected
def api_sync_projects_sheet():
    try:
        count = current_app.extensions["project_service"].sync_all_to_sheet()
        return jsonify(
            {
                "status": "success",
                "count": count,
                "message": f"Synced all {count} project(s) and extra case-study/video columns to Google Sheets.",
            }
        )
    except (ValueError, SheetsServiceError) as exc:
        return _json_error(str(exc), 503 if isinstance(exc, SheetsServiceError) else 400)


@admin_bp.route("/api/projects/ai-fill", methods=["POST"])
@api_admin_required
@csrf_protected
def api_ai_fill_project():
    payload = request.get_json(silent=True) or {}
    github_url = str(payload.get("github_url", "")).strip()
    extra_notes = str(payload.get("extra_notes", "")).strip()
    try:
        result = current_app.extensions["gemini_project_service"].analyze_github_repo(
            github_url=github_url,
            extra_notes=extra_notes,
        )
        meta = result.get("meta") or {}
        return jsonify(
            {
                "status": "success",
                "message": f"Analyzed {meta.get('repo_full_name', 'repository')} ({meta.get('files_inspected', 0)} files) with Gemini AI!",
                **result,
            }
        )
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except GeminiServiceError as exc:
        return _json_error(str(exc), exc.status_code)
    except Exception as exc:
        logger.exception("Unexpected error during Gemini AI project fill: %s", exc)
        return _json_error(f"AI analysis failed unexpectedly: {exc}", 502)


@admin_bp.route("/api/gemini/test", methods=["POST"])
@api_admin_required
@csrf_protected
def api_test_gemini():
    ok, msg = current_app.extensions["gemini_project_service"].test_connection()
    if not ok:
        return _json_error(msg, 400)
    return jsonify({"status": "success", "message": msg})


# Profile API
@admin_bp.route("/api/profile", methods=["GET"])
@api_admin_required
def api_get_profile():
    force = parse_bool(request.args.get("refresh", False))
    profile, warning = current_app.extensions["profile_service"].get(force_refresh=force)
    return jsonify({"status": "success", "profile": profile, "warning": warning})


@admin_bp.route("/api/profile", methods=["POST", "PUT"])
@api_admin_required
@csrf_protected
def api_save_profile():
    payload = request.get_json(silent=True) or {}
    try:
        saved = current_app.extensions["profile_service"].save(payload)
        return jsonify({"status": "success", "message": "Profile updated successfully.", "profile": saved})
    except (ValueError, SheetsServiceError) as exc:
        return _json_error(str(exc), 400 if isinstance(exc, ValueError) else 503)


# Generic helper for collection CRUD routes
def _register_collection_api(endpoint_prefix: str, service_key: str, entity_label: str):
    @admin_bp.route(f"/api/{endpoint_prefix}", methods=["GET"], endpoint=f"api_list_{service_key}")
    @api_admin_required
    def _list():
        force = parse_bool(request.args.get("refresh", False))
        items, warning = current_app.extensions[service_key].list_all(force_refresh=force)
        return jsonify({"status": "success", "items": items, "warning": warning})

    @admin_bp.route(f"/api/{endpoint_prefix}", methods=["POST"], endpoint=f"api_create_{service_key}")
    @api_admin_required
    @csrf_protected
    def _create():
        payload = request.get_json(silent=True) or {}
        try:
            created = current_app.extensions[service_key].create(payload)
            return jsonify({"status": "success", "message": f"{entity_label} added.", "item": created}), 201
        except (ValueError, SheetsServiceError) as exc:
            return _json_error(str(exc), 400 if isinstance(exc, ValueError) else 503)

    @admin_bp.route(f"/api/{endpoint_prefix}/<item_id>", methods=["PUT", "PATCH"], endpoint=f"api_update_{service_key}")
    @api_admin_required
    @csrf_protected
    def _update(item_id: str):
        payload = request.get_json(silent=True) or {}
        try:
            updated = current_app.extensions[service_key].update(item_id, payload)
            return jsonify({"status": "success", "message": f"{entity_label} updated.", "item": updated})
        except LookupError as exc:
            return _json_error(str(exc), 404)
        except (ValueError, SheetsServiceError) as exc:
            return _json_error(str(exc), 400 if isinstance(exc, ValueError) else 503)

    @admin_bp.route(f"/api/{endpoint_prefix}/<item_id>/archive", methods=["POST"], endpoint=f"api_archive_{service_key}")
    @api_admin_required
    @csrf_protected
    def _archive(item_id: str):
        try:
            archived = current_app.extensions[service_key].archive(item_id)
            return jsonify({"status": "success", "message": f"{entity_label} archived.", "item": archived})
        except LookupError as exc:
            return _json_error(str(exc), 404)
        except SheetsServiceError as exc:
            return _json_error(str(exc), 503)

    @admin_bp.route(f"/api/{endpoint_prefix}/<item_id>/restore", methods=["POST"], endpoint=f"api_restore_{service_key}")
    @api_admin_required
    @csrf_protected
    def _restore(item_id: str):
        payload = request.get_json(silent=True) or {}
        default_status = "active" if service_key == "services_cms_service" else "published"
        target_status = str(payload.get("status", default_status)).strip().lower()
        try:
            restored = current_app.extensions[service_key].restore(item_id, target_status=target_status)
            return jsonify({"status": "success", "message": f"{entity_label} restored.", "item": restored})
        except LookupError as exc:
            return _json_error(str(exc), 404)
        except SheetsServiceError as exc:
            return _json_error(str(exc), 503)

    @admin_bp.route(f"/api/{endpoint_prefix}/<item_id>", methods=["DELETE"], endpoint=f"api_delete_{service_key}")
    @admin_bp.route(f"/api/{endpoint_prefix}/<item_id>/delete", methods=["POST"], endpoint=f"api_delete_post_{service_key}")
    @api_admin_required
    @csrf_protected
    def _delete(item_id: str):
        try:
            deleted = current_app.extensions[service_key].delete(item_id)
            return jsonify({"status": "success", "message": f"{entity_label} deleted permanently.", "item": deleted})
        except LookupError as exc:
            return _json_error(str(exc), 404)
        except SheetsServiceError as exc:
            return _json_error(str(exc), 503)

    @admin_bp.route(f"/api/{endpoint_prefix}/reorder", methods=["POST"], endpoint=f"api_reorder_{service_key}")
    @api_admin_required
    @csrf_protected
    def _reorder():
        payload = request.get_json(silent=True) or {}
        ordered_ids = payload.get("ordered_ids")
        if not isinstance(ordered_ids, list) or not ordered_ids:
            return _json_error("ordered_ids must be a non-empty list.", 400)
        try:
            updated = current_app.extensions[service_key].update_order([str(x) for x in ordered_ids])
            return jsonify({"status": "success", "message": f"{entity_label} order saved.", "items": updated})
        except SheetsServiceError as exc:
            return _json_error(str(exc), 503)


_register_collection_api("skills", "skills_service", "Skill")
_register_collection_api("experience", "experience_service", "Experience")
_register_collection_api("education", "education_service", "Education")
_register_collection_api("services", "services_cms_service", "Service")
_register_collection_api("ongoing", "ongoing_projects_service", "Ongoing Project")
_register_collection_api("reels", "reels_service", "AI Reel")


@admin_bp.route("/reels")
@admin_required
def reels_page():
    ext = current_app.extensions
    force = parse_bool(request.args.get("refresh", False))
    needs_hydration = (
        not force
        and ext["sheets_client"].is_cms_configured()
        and ext["reels_service"].get_cached_only() is None
    )
    items = ext["reels_service"].list_all(force_refresh=True)[0] if force else (
        [] if needs_hydration else ext["reels_service"].list_all()[0]
    )
    return render_template(
        "admin/reels.html",
        active_nav="reels",
        items=items,
        warning=None,
        needs_hydration=needs_hydration,
        sheets_configured=ext["sheets_client"].is_cms_configured(),
        cloudinary_configured=ext["image_service"].has_external_storage,
    )


@admin_bp.route("/content")
@admin_required
def content_page():
    ext = current_app.extensions
    force = parse_bool(request.args.get("refresh", False))
    needs_hydration = (
        not force
        and ext["sheets_client"].is_cms_configured()
        and ext["content_pages_service"].get_cached_only() is None
    )
    if force:
        items = ext["content_pages_service"].list_admin_summary(force_refresh=True)[0]
    elif needs_hydration:
        items = []
    else:
        items = ext["content_pages_service"].list_admin_summary()[0]

    base_url = request.host_url.rstrip("/")
    for it in items:
        it["share_url"] = f"{base_url}/content/{it['slug']}"
        it["share_path"] = f"/content/{it['slug']}"

    return render_template(
        "admin/content.html",
        active_nav="content",
        items=items,
        warning=None,
        needs_hydration=needs_hydration,
        sheets_configured=ext["sheets_client"].is_cms_configured(),
        cloudinary_configured=ext["image_service"].has_external_storage,
    )


@admin_bp.route("/api/reels/inspect", methods=["POST"])
@api_admin_required
@csrf_protected
def api_inspect_reel():
    payload = request.get_json(silent=True) or {}
    reel_url = str(payload.get("url", "")).strip()
    try:
        meta = fetch_instagram_reel_metadata(reel_url)
        dup = current_app.extensions["reels_service"].find_duplicate({"instagram_url": meta.get("instagram_url") or reel_url})
        if dup:
            meta["already_uploaded"] = True
            meta["existing_title"] = str(dup.get("title") or "")
            meta["warning"] = f"Already uploaded ('{dup.get('title') or dup.get('id')}')."
        else:
            meta["already_uploaded"] = False
        return jsonify({"status": "success", **meta})
    except ValueError as exc:
        return _json_error(str(exc), 400)


@admin_bp.route("/api/dashboard/extras", methods=["GET"])
@api_admin_required
def api_dashboard_extras():
    ext = current_app.extensions
    reels, reels_err = ext["reels_service"].list_all()
    content_items, content_err = ext["content_pages_service"].list_admin_summary()
    base_url = request.host_url.rstrip("/")
    for it in content_items:
        it["share_url"] = f"{base_url}/content/{it['slug']}"
        it["share_path"] = f"/content/{it['slug']}"
    return jsonify(
        {
            "status": "success",
            "reels": reels,
            "content_pages": content_items,
            "warning": reels_err or content_err,
        }
    )


@admin_bp.route("/api/content-pages", methods=["GET"])
@api_admin_required
def api_list_content_pages():
    ext = current_app.extensions
    force = parse_bool(request.args.get("refresh", False))
    items, warning = ext["content_pages_service"].list_admin_summary(force_refresh=force)
    base_url = request.host_url.rstrip("/")
    for it in items:
        it["share_url"] = f"{base_url}/content/{it['slug']}"
        it["share_path"] = f"/content/{it['slug']}"
    return jsonify({"status": "success", "items": items, "warning": warning})


@admin_bp.route("/api/content-pages/upload", methods=["POST"])
@api_admin_required
@csrf_protected
def api_upload_content_page():
    ext = current_app.extensions
    svc = ext["content_pages_service"]
    img_svc = ext["image_service"]
    try:
        file_obj = request.files.get("html_file") or request.files.get("file")
        if file_obj is not None:
            fname = str(file_obj.filename or "").strip()
            ext_part = fname.rsplit(".", 1)[1].lower() if "." in fname else ""
            if ext_part not in {"html", "htm"}:
                return _json_error("Only .html or .htm files are allowed.", 400)
            raw_bytes = file_obj.read()
            title = str(request.form.get("title", "")).strip()
            slug = str(request.form.get("slug", "")).strip()
            storage_mode = str(request.form.get("storage_mode", "auto")).strip().lower()
            created = svc.create_from_upload(
                title=title,
                raw_bytes=raw_bytes,
                filename=fname,
                slug=slug,
                image_service=img_svc,
                storage_mode=storage_mode,
            )
        else:
            payload = request.get_json(silent=True) if request.is_json else None
            src = payload if isinstance(payload, dict) else request.form
            external_url = str(src.get("external_url") or src.get("storage_url") or "").strip()
            title = str(src.get("title", "")).strip()
            slug = str(src.get("slug", "")).strip()
            if external_url:
                created = svc.create_from_external_url(
                    title=title,
                    external_url=external_url,
                    slug=slug,
                )
            else:
                html_body = str(src.get("html_content", "") or "")
                raw_bytes = html_body.encode("utf-8")
                fname = str(src.get("filename", "") or "page.html").strip()
                storage_mode = str(src.get("storage_mode", "auto")).strip().lower()
                created = svc.create_from_upload(
                    title=title,
                    raw_bytes=raw_bytes,
                    filename=fname,
                    slug=slug,
                    image_service=img_svc,
                    storage_mode=storage_mode,
                )

        summary = {
            "id": created["id"],
            "title": created["title"],
            "slug": created["slug"],
            "filename": created["filename"],
            "storage_url": created.get("storage_url", ""),
            "storage_provider": infer_content_storage_provider(created),
            "size_bytes": created.get("size_bytes", 0),
            "status": created.get("status", "active"),
            "created_at": created.get("created_at", ""),
            "updated_at": created.get("updated_at", ""),
            "share_url": url_for("public.view_content_page", slug=created["slug"], _external=True),
            "share_path": f"/content/{created['slug']}",
        }
        return jsonify({"status": "success", "message": "HTML content page saved & share link ready!", "item": summary}), 201
    except (ValueError, RuntimeError, SheetsServiceError) as exc:
        code = 400 if isinstance(exc, ValueError) else 503
        return _json_error(str(exc), code)


@admin_bp.route("/api/content-pages/<item_id>", methods=["PUT", "PATCH"])
@api_admin_required
@csrf_protected
def api_update_content_page(item_id: str):
    svc = current_app.extensions["content_pages_service"]
    payload = request.get_json(silent=True) or {}
    existing = svc.get_by_id(item_id)
    if not existing:
        return _json_error(f"Content page '{item_id}' not found.", 404)
    merged = {**existing, **payload}
    if payload.get("slug") and payload.get("slug") != existing.get("slug"):
        merged["slug"] = svc.ensure_unique_slug(str(payload["slug"]), exclude_id=item_id)
    try:
        updated = svc.update(item_id, merged)
        return jsonify(
            {
                "status": "success",
                "message": "Content page updated.",
                "item": {
                    **{k: v for k, v in updated.items() if k != "html_content"},
                    "share_url": url_for("public.view_content_page", slug=updated["slug"], _external=True),
                    "share_path": f"/content/{updated['slug']}",
                },
            }
        )
    except (ValueError, SheetsServiceError) as exc:
        return _json_error(str(exc), 400 if isinstance(exc, ValueError) else 503)


@admin_bp.route("/api/content-pages/<item_id>", methods=["DELETE"])
@admin_bp.route("/api/content-pages/<item_id>/delete", methods=["POST"])
@api_admin_required
@csrf_protected
def api_delete_content_page(item_id: str):
    try:
        deleted = current_app.extensions["content_pages_service"].delete(item_id)
        if not deleted:
            return _json_error(f"Content page '{item_id}' not found.", 404)
        return jsonify({"status": "success", "message": "Content page deleted."})
    except SheetsServiceError as exc:
        return _json_error(str(exc), 503)


def _guess_categories_from_technologies(technologies: list[str]) -> list[str]:
    joined = " ".join(technologies or []).lower()
    cats: list[str] = []
    if any(k in joined for k in ("nlp", "rag", "llm", "transformer", "langchain")):
        cats.append("nlp")
    if any(k in joined for k in ("vision", "opencv", "yolo", "cnn")):
        cats.append("computer-vision")
    if any(k in joined for k in ("tensorflow", "pytorch", "keras", "deep")):
        cats.append("deep-learning")
    if any(k in joined for k in ("flask", "django", "fastapi", "react", "wordpress", "web")):
        cats.append("web-app")
    if any(k in joined for k in ("iot", "tinyml", "esp32", "edge")):
        cats.append("iot-tinyml")
    if not cats:
        cats.append("machine-learning")
    return cats


@admin_bp.route("/api/ongoing/<item_id>/promote", methods=["POST"])
@api_admin_required
@csrf_protected
def api_promote_ongoing_project(item_id: str):
    """Move an ongoing project into Projects as a Draft and archive the ongoing entry."""
    ext = current_app.extensions
    ongoing_svc = ext["ongoing_projects_service"]
    project_svc = ext["project_service"]

    ongoing_item = ongoing_svc.get_by_id(item_id)
    if not ongoing_item:
        return _json_error(f"Ongoing project '{item_id}' not found.", 404)

    techs = ongoing_item.get("technologies", [])
    cats = _guess_categories_from_technologies(techs)
    desc = ongoing_item.get("description") or ongoing_item.get("title")

    try:
        created_project = project_svc.create(
            {
                "title": ongoing_item["title"],
                "short_description": desc,
                "full_description": desc,
                "category": cats[0],
                "categories": cats,
                "technologies": techs,
                "status": "draft",
                "featured": False,
                "pinned": False,
            }
        )
        ongoing_svc.archive(item_id)
        edit_url = url_for("admin.project_edit_page", project_id=created_project["id"], promoted="1")
        return jsonify(
            {
                "status": "success",
                "message": "Moved to Projects as Draft! Complete the remaining details and publish.",
                "project": created_project,
                "redirect": edit_url,
            }
        )
    except (ValueError, SheetsServiceError) as exc:
        return _json_error(str(exc), 400 if isinstance(exc, ValueError) else 503)


# Settings, Password, Cache, Sheets Operations
@admin_bp.route("/api/settings", methods=["GET"])
@api_admin_required
def api_get_settings():
    ext = current_app.extensions
    force = parse_bool(request.args.get("refresh", False))
    settings, warning = ext["settings_service"].get(force_refresh=force)
    sheets_status = ext["sheets_client"].test_connection()
    email_ok, email_status_msg = EmailService.is_configured()
    return jsonify(
        {
            "status": "success",
            "settings": settings,
            "sheets_status": sheets_status,
            "warning": warning,
            "cache_keys": ext["cache_service"].keys(),
            "email_configured": email_ok,
            "email_status_msg": email_status_msg,
        }
    )


@admin_bp.route("/api/settings", methods=["POST", "PUT"])
@api_admin_required
@csrf_protected
def api_save_settings():
    payload = request.get_json(silent=True) or {}
    try:
        saved = current_app.extensions["settings_service"].save(payload)
        return jsonify({"status": "success", "message": "Settings saved.", "settings": saved})
    except (ValueError, SheetsServiceError) as exc:
        return _json_error(str(exc), 400 if isinstance(exc, ValueError) else 503)


@admin_bp.route("/api/settings/password", methods=["POST"])
@api_admin_required
@csrf_protected
def api_update_password():
    payload = request.get_json(silent=True) or {}
    current_pw = payload.get("current_password", "")
    new_pw = payload.get("new_password", "")
    confirm_pw = payload.get("confirm_password", "")
    if new_pw != confirm_pw:
        return _json_error("New password and confirmation do not match.", 400)
    ok, msg, generated_hash = current_app.extensions["auth_service"].update_password(current_pw, new_pw)
    if not ok:
        return _json_error(msg, 400)
    return jsonify({"status": "success", "message": msg, "generated_hash": generated_hash})


@admin_bp.route("/api/cache/refresh", methods=["POST"])
@api_admin_required
@csrf_protected
def api_refresh_cache():
    from app import warm_cms_batch

    ext = current_app.extensions
    ext["cache_service"].invalidate()
    ext["sheets_client"].reset_client()
    warm_cms_batch(cast(Any, current_app)._get_current_object(), force_refresh=False)
    sheets_status = ext["sheets_client"].test_connection()
    return jsonify(
        {
            "status": "success",
            "message": "CMS cache cleared and refreshed in one batch from Google Sheets.",
            "sheets_status": sheets_status,
        }
    )


@admin_bp.route("/api/sheets/test", methods=["POST"])
@api_admin_required
@csrf_protected
def api_test_sheets():
    sheets_status = current_app.extensions["sheets_client"].test_connection()
    return jsonify({"status": "success", "sheets_status": sheets_status})


@admin_bp.route("/api/sheets/seed", methods=["POST"])
@api_admin_required
@csrf_protected
def api_seed_sheets():
    payload = request.get_json(silent=True) or {}
    overwrite = parse_bool(payload.get("overwrite", False))
    ext = current_app.extensions
    try:
        counts = {
            "Projects": ext["project_service"].seed_defaults(overwrite=overwrite),
            "Profile": ext["profile_service"].seed_default(overwrite=overwrite),
            "Skills": ext["skills_service"].seed_defaults(overwrite=overwrite),
            "Experience": ext["experience_service"].seed_defaults(overwrite=overwrite),
            "Education": ext["education_service"].seed_defaults(overwrite=overwrite),
            "Services": ext["services_cms_service"].seed_defaults(overwrite=overwrite),
            "OngoingProjects": ext["ongoing_projects_service"].seed_defaults(overwrite=overwrite),
            "Reels": ext["reels_service"].seed_defaults(overwrite=overwrite),
            "ContentPages": ext["content_pages_service"].seed_defaults(overwrite=overwrite),
            "Settings": ext["settings_service"].seed_default(overwrite=overwrite),
        }
        counts.update(ext["analytics_service"].seed_worksheets())
        ext["cache_service"].invalidate()
        return jsonify(
            {
                "status": "success",
                "message": "Google Sheets seeded with portfolio data.",
                "seeded_counts": counts,
            }
        )
    except SheetsServiceError as exc:
        return _json_error(str(exc), 503)


# Image upload & validation
@admin_bp.route("/api/images/upload", methods=["POST"])
@api_admin_required
@csrf_protected
def api_upload_image():
    image_service = current_app.extensions["image_service"]
    file_obj = request.files.get("image")
    try:
        result = image_service.save_uploaded_image(file_obj)
        return jsonify({"status": "success", **result})
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except Exception as exc:
        logger.error("Image upload failed: %s", exc)
        return _json_error(f"Image upload failed: {exc}", 500)


@admin_bp.route("/api/files/upload", methods=["POST"])
@api_admin_required
@csrf_protected
def api_upload_file():
    image_service = current_app.extensions["image_service"]
    file_obj = request.files.get("file")
    try:
        result = image_service.save_uploaded_file(file_obj)
        return jsonify({"status": "success", **result})
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except Exception as exc:
        logger.error("File upload failed: %s", exc)
        return _json_error(f"File upload failed: {exc}", 500)


@admin_bp.route("/api/videos/upload", methods=["POST"])
@api_admin_required
@csrf_protected
def api_upload_video():
    image_service = current_app.extensions["image_service"]
    file_obj = request.files.get("video") or request.files.get("file")
    try:
        result = image_service.save_uploaded_video(file_obj)
        return jsonify({"status": "success", **result})
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except Exception as exc:
        logger.error("Video upload failed: %s", exc)
        return _json_error(f"Video upload failed: {exc}", 500)


@admin_bp.route("/api/cloudinary/test", methods=["POST"])
@api_admin_required
@csrf_protected
def api_test_cloudinary():
    ok, msg = current_app.extensions["image_service"].test_cloudinary_connection()
    if not ok:
        return _json_error(msg, 400)
    return jsonify({"status": "success", "message": msg})


@admin_bp.route("/api/cloudinary/assets", methods=["GET"])
@api_admin_required
def api_list_cloudinary_assets():
    image_service = current_app.extensions["image_service"]
    resource_type = request.args.get("resource_type", "all").strip().lower()
    image_cursor = request.args.get("image_cursor", "").strip()
    raw_cursor = request.args.get("raw_cursor", "").strip()
    try:
        max_results = int(request.args.get("max_results", 100) or 100)
    except ValueError:
        max_results = 100
    try:
        data = image_service.list_cloudinary_assets(
            resource_type=resource_type,
            max_results=max_results,
            image_cursor=image_cursor,
            raw_cursor=raw_cursor,
        )
        return jsonify({"status": "success", **data})
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except Exception as exc:
        logger.error("Cloudinary assets list failed: %s", exc)
        return _json_error(f"Unable to load Cloudinary assets: {exc}", 502)


@admin_bp.route("/api/cloudinary/assets/upload", methods=["POST"])
@api_admin_required
@csrf_protected
def api_upload_cloudinary_asset():
    image_service = current_app.extensions["image_service"]
    file_obj = request.files.get("file") or request.files.get("image")
    try:
        result = image_service.upload_media_library_asset(file_obj)
        return jsonify({"status": "success", **result})
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except Exception as exc:
        logger.error("Cloudinary asset upload failed: %s", exc)
        return _json_error(f"Upload failed: {exc}", 500)


@admin_bp.route("/api/cloudinary/assets/replace", methods=["POST"])
@api_admin_required
@csrf_protected
def api_replace_cloudinary_asset():
    image_service = current_app.extensions["image_service"]
    file_obj = request.files.get("file") or request.files.get("image")
    public_id = request.form.get("public_id", "").strip()
    resource_type = request.form.get("resource_type", "image").strip().lower()
    try:
        result = image_service.replace_cloudinary_asset(
            file_storage=file_obj,
            public_id=public_id,
            resource_type=resource_type,
        )
        return jsonify(
            {
                "status": "success",
                "message": "Asset replaced directly on Cloudinary CDN!",
                "asset": result,
            }
        )
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except Exception as exc:
        logger.error("Cloudinary asset replace failed (%s): %s", public_id, exc)
        return _json_error(f"Asset replacement failed: {exc}", 500)


@admin_bp.route("/api/cloudinary/assets", methods=["DELETE"])
@admin_bp.route("/api/cloudinary/assets/delete", methods=["POST"])
@api_admin_required
@csrf_protected
def api_delete_cloudinary_asset():
    image_service = current_app.extensions["image_service"]
    payload = request.get_json(silent=True) or {}
    public_id = str(payload.get("public_id", "")).strip()
    resource_type = str(payload.get("resource_type", "image")).strip().lower()
    try:
        result = image_service.delete_cloudinary_asset(public_id=public_id, resource_type=resource_type)
        return jsonify({"status": "success", "message": "Deleted permanently from Cloudinary.", **result})
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except Exception as exc:
        logger.error("Cloudinary asset delete failed (%s): %s", public_id, exc)
        return _json_error(f"Cloudinary delete failed: {exc}", 502)


@admin_bp.route("/api/cloudinary/apply", methods=["POST"])
@api_admin_required
@csrf_protected
def api_apply_cloudinary_asset():
    ext = current_app.extensions
    payload = request.get_json(silent=True) or {}
    target = str(payload.get("target", "")).strip().lower()
    raw_url = str(payload.get("url", "")).strip()
    project_id = str(payload.get("project_id", "")).strip()

    try:
        clean_url = normalize_url(raw_url, "Asset URL", allow_relative=True)
        if not clean_url:
            raise ValueError("A valid asset URL is required.")

        if target == "content_page":
            raw_title = str(payload.get("title") or clean_url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]).strip()
            clean_title = raw_title.rsplit(".", 1)[0].replace("-", " ").replace("_", " ").strip() or "HTML Page"
            created = ext["content_pages_service"].create_from_external_url(
                title=clean_title,
                external_url=clean_url,
            )
            share_path = f"/content/{created['slug']}"
            return jsonify(
                {
                    "status": "success",
                    "message": f"Shareable HTML page created: {share_path}",
                    "share_path": share_path,
                    "share_url": url_for("public.view_content_page", slug=created["slug"], _external=True),
                }
            )

        if target in {"profile_image", "resume_pdf"}:
            profile, err = ext["profile_service"].get(force_refresh=True)
            if err and not ext["sheets_client"].is_cms_configured():
                raise SheetsServiceError(err)
            updated_payload = dict(profile or ext["profile_service"].default_data)
            if not str(updated_payload.get("full_name") or "").strip():
                updated_payload["full_name"] = "ShubCodeX"
            if target == "profile_image":
                updated_payload["profile_image_url"] = clean_url
                label = "Profile photo updated & synced to Google Sheets!"
            else:
                updated_payload["resume_url"] = clean_url
                label = "Resume / CV PDF updated & synced to Google Sheets!"
            saved = ext["profile_service"].save(updated_payload)
            return jsonify({"status": "success", "message": label, "profile": saved})

        if target in {"project_thumbnail", "project_screenshot", "project_docs"}:
            if not project_id:
                raise ValueError("Please select a project to update.")
            projects, err = ext["project_service"].list_all(force_refresh=True)
            if err:
                raise SheetsServiceError(err)
            existing = next((p for p in projects if str(p.get("id", "")).strip() == project_id), None)
            if not existing:
                raise LookupError(f"Project '{project_id}' not found.")

            if target == "project_thumbnail":
                updated = ext["project_service"].update(project_id, {"thumbnail_url": clean_url})
                label = f"Cover thumbnail updated for '{updated['title']}'!"
            elif target == "project_docs":
                updated = ext["project_service"].update(project_id, {"docs_url": clean_url})
                label = f"Documentation URL updated for '{updated['title']}'!"
            else:
                shots = list(existing.get("screenshots") or [])
                if clean_url not in shots:
                    shots.append(clean_url)
                updated = ext["project_service"].update(project_id, {"screenshots": shots})
                label = f"Screenshot added to '{updated['title']}'!"
            return jsonify({"status": "success", "message": label, "project": updated})

        raise ValueError("Invalid apply target.")
    except (ValueError, LookupError, SheetsServiceError) as exc:
        code = 404 if isinstance(exc, LookupError) else (503 if isinstance(exc, SheetsServiceError) else 400)
        return _json_error(str(exc), code)


@admin_bp.route("/api/images/validate", methods=["POST"])
@api_admin_required
@csrf_protected
def api_validate_image():
    payload = request.get_json(silent=True) or {}
    url = str(payload.get("url", ""))
    ok, result = current_app.extensions["image_service"].validate_image_url(url)
    if not ok:
        return _json_error(result, 400)
    return jsonify({"status": "success", "url": result})


@admin_bp.route("/api/requests", methods=["GET"])
@api_admin_required
def api_list_requests():
    data = current_app.extensions["analytics_service"].get_service_requests(
        search=request.args.get("q", ""),
        service_filter=request.args.get("service", "all"),
        status_filter=request.args.get("status", "all"),
        force_refresh=parse_bool(request.args.get("refresh", False)),
    )
    return jsonify({"status": "success", **data})


@admin_bp.route("/api/requests/<int:row_index>/status", methods=["POST", "PUT"])
@api_admin_required
@csrf_protected
def api_update_request_status(row_index: int):
    payload = request.get_json(silent=True) or {}
    new_status = str(payload.get("status", "")).strip()
    try:
        updated = current_app.extensions["analytics_service"].update_request_status(row_index, new_status)
        return jsonify({"status": "success", "message": f"Request marked as {new_status}.", "request": updated})
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except LookupError as exc:
        return _json_error(str(exc), 404)
    except SheetsServiceError as exc:
        return _json_error(str(exc), 503)


@admin_bp.route("/api/requests/<int:row_index>", methods=["DELETE"])
@admin_bp.route("/api/requests/<int:row_index>/delete", methods=["POST"])
@api_admin_required
@csrf_protected
def api_delete_request(row_index: int):
    try:
        deleted = current_app.extensions["analytics_service"].delete_request(row_index)
        return jsonify({"status": "success", "message": "Service request deleted permanently.", **deleted})
    except ValueError as exc:
        return _json_error(str(exc), 400)
    except LookupError as exc:
        return _json_error(str(exc), 404)
    except SheetsServiceError as exc:
        return _json_error(str(exc), 503)


@admin_bp.route("/api/email/test", methods=["POST"])
@api_admin_required
@csrf_protected
def api_test_email():
    payload = request.get_json(silent=True) or {}
    recipient = str(payload.get("recipient", "")).strip()
    ok, msg = EmailService.send_test_email(recipient=recipient)
    if not ok:
        return _json_error(msg, 400)
    return jsonify({"status": "success", "message": msg})
