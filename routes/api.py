"""Public read-only JSON APIs for portfolio frontend."""

from __future__ import annotations

from typing import Any, cast
from flask import Blueprint, current_app, jsonify, request

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/projects", methods=["GET"])
def list_public_projects():
    """Return strictly published projects. Draft and archived items are never returned."""
    project_service = current_app.extensions["project_service"]
    featured_param = (request.args.get("featured") or "").strip().lower()
    featured_only = featured_param in ("1", "true", "yes")
    category = (request.args.get("category") or "").strip()
    search = (request.args.get("q") or "").strip().lower()

    limit = None
    raw_limit = request.args.get("limit")
    if raw_limit:
        try:
            limit = max(1, min(100, int(raw_limit)))
        except ValueError:
            return jsonify({"status": "error", "message": "Invalid limit parameter."}), 400

    snap = None
    if (
        not current_app.config.get("TESTING")
        and current_app.extensions["sheets_client"].is_cms_configured()
        and project_service.get_cached_only() is None
    ):
        snap = current_app.extensions["cache_service"].load_public_snapshot(project_service.CACHE_KEY)

    if isinstance(snap, list) and snap:
        from app import trigger_background_warm

        projects = project_service.filter_and_sort_public(
            snap,
            featured_only=featured_only,
            category=category,
            limit=None if search else limit,
        )
        is_fallback = True
        trigger_background_warm(cast(Any, current_app)._get_current_object())
    else:
        projects, is_fallback = project_service.list_public(
            featured_only=featured_only,
            category=category,
            limit=None if search else limit,
        )

    if search:
        projects = [
            p
            for p in projects
            if search in p.get("title", "").lower()
            or search in p.get("short_description", "").lower()
            or any(search in t.lower() for t in p.get("technologies", []))
        ]
        if limit:
            projects = projects[:limit]

    return jsonify(
        {
            "status": "success",
            "count": len(projects),
            "fallback": is_fallback,
            "projects": projects,
        }
    )


@api_bp.route("/projects/<slug_or_id>", methods=["GET"])
def get_public_project(slug_or_id: str):
    """Return a single published project by slug or ID, or 404."""
    project_service = current_app.extensions["project_service"]
    project = project_service.get_public_by_slug(slug_or_id)
    if not project:
        return jsonify({"status": "error", "message": "Project not found."}), 404
    return jsonify({"status": "success", "project": project})


@api_bp.route("/portfolio", methods=["GET"])
def get_public_portfolio():
    """Return public portfolio metadata, warming cold Google Sheets tabs in one batch request."""
    from app import warm_cms_batch

    ext = current_app.extensions
    app_obj = cast(Any, current_app)._get_current_object()
    warm_cms_batch(app_obj, force_refresh=False)

    results = {
        "profile": ext["profile_service"].get_public(),
        "skills": ext["skills_service"].list_public(),
        "skills_grouped": ext["skills_service"].grouped_public(),
        "experience": ext["experience_service"].list_public(),
        "education": ext["education_service"].list_public(),
        "services": ext["services_cms_service"].list_public(),
        "ongoing_projects": ext["ongoing_projects_service"].list_public(),
        "reels": ext["reels_service"].list_public(),
        "settings": ext["settings_service"].get_public(),
    }

    return jsonify({"status": "success", **results})


@api_bp.route("/health", methods=["GET"])
def health():
    """Lightweight health check endpoint for Render."""
    sheets = current_app.extensions["sheets_client"]
    return jsonify(
        {
            "status": "ok",
            "sheets_configured": sheets.is_cms_configured(),
        }
    )
