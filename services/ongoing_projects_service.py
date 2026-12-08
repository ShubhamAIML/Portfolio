"""Ongoing Projects CMS service."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from models.schemas import (
    ONGOING_PROJECTS_HEADERS,
    VALID_ITEM_STATUSES,
    parse_int,
    parse_list,
    utc_now_iso,
)
from services.base_cms_service import BaseCollectionService
from services.cache_service import CacheService
from services.default_seed import DEFAULT_ONGOING_PROJECTS
from services.google_sheets import GoogleSheetsClient


def normalize_ongoing_project(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    title = str(data.get("title", "")).strip()
    if not title:
        raise ValueError("Ongoing project title is required.")
    progress = max(0, min(100, parse_int(data.get("progress", 0), default=0)))
    status = str(data.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        raise ValueError("Status must be published, draft, or archived.")
    return {
        "id": str(data.get("id", "")).strip(),
        "title": title,
        "description": str(data.get("description", "")).strip(),
        "icon": str(data.get("icon", "")).strip() or "fas fa-rocket",
        "stage_label": str(data.get("stage_label", "")).strip() or "Development",
        "progress": progress,
        "technologies": parse_list(data.get("technologies")),
        "timeline_text": str(data.get("timeline_text", "")).strip(),
        "display_order": parse_int(data.get("display_order", 100), default=100),
        "status": status,
        "updated_at": utc_now_iso(),
    }


def serialize_ongoing_row(item: Dict[str, Any]) -> List[str]:
    return [
        str(item.get("id", "")),
        str(item.get("title", "")),
        str(item.get("description", "")),
        str(item.get("icon", "")),
        str(item.get("stage_label", "")),
        str(item.get("progress", 0)),
        json.dumps(item.get("technologies", [])),
        str(item.get("timeline_text", "")),
        str(item.get("display_order", 100)),
        str(item.get("status", "published")),
        str(item.get("updated_at", "")),
    ]


def deserialize_ongoing_row(row: Dict[str, str]) -> Dict[str, Any]:
    status = str(row.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        status = "published"
    return {
        "id": str(row.get("id", "")).strip(),
        "title": str(row.get("title", "")).strip(),
        "description": str(row.get("description", "")).strip(),
        "icon": str(row.get("icon", "")).strip() or "fas fa-rocket",
        "stage_label": str(row.get("stage_label", "")).strip() or "Development",
        "progress": max(0, min(100, parse_int(row.get("progress", 0), default=0))),
        "technologies": parse_list(row.get("technologies")),
        "timeline_text": str(row.get("timeline_text", "")).strip(),
        "display_order": parse_int(row.get("display_order", 100), default=100),
        "status": status,
        "updated_at": str(row.get("updated_at", "")).strip(),
    }


class OngoingProjectsService(BaseCollectionService):
    """Manages ongoing research and development projects shown in #ongoing-projects."""

    def __init__(self, sheets_client: GoogleSheetsClient, cache: CacheService):
        super().__init__(
            sheets_client=sheets_client,
            cache=cache,
            worksheet_name="OngoingProjects",
            headers=ONGOING_PROJECTS_HEADERS,
            cache_key="cms:ongoing_projects",
            default_items=DEFAULT_ONGOING_PROJECTS,
            deserializer=deserialize_ongoing_row,
            serializer=serialize_ongoing_row,
            normalizer=normalize_ongoing_project,
            id_prefix="ong",
            public_statuses=("published",),
        )
