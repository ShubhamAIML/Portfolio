"""Experience CMS service."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from models.schemas import (
    EXPERIENCE_HEADERS,
    VALID_ITEM_STATUSES,
    parse_bool,
    parse_int,
    parse_list,
    utc_now_iso,
)
from services.base_cms_service import BaseCollectionService
from services.cache_service import CacheService
from services.default_seed import DEFAULT_EXPERIENCE
from services.google_sheets import GoogleSheetsClient


def normalize_experience(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    company_name = str(data.get("company_name", "")).strip()
    job_title = str(data.get("job_title", "")).strip()
    if not company_name or not job_title:
        raise ValueError("Company name and job title are required.")

    is_current = parse_bool(data.get("is_current", False))
    end_date = "Present" if is_current else str(data.get("end_date", "")).strip()
    status = str(data.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        raise ValueError("Experience status must be published, draft, or archived.")

    return {
        "id": str(data.get("id", "")).strip(),
        "company_name": company_name,
        "job_title": job_title,
        "employment_type": str(data.get("employment_type", "")).strip(),
        "location": str(data.get("location", "")).strip(),
        "start_date": str(data.get("start_date", "")).strip(),
        "end_date": end_date,
        "is_current": is_current,
        "description": str(data.get("description", "")).strip(),
        "technologies": parse_list(data.get("technologies")),
        "display_order": parse_int(data.get("display_order", 100), default=100),
        "status": status,
        "updated_at": utc_now_iso(),
    }


def serialize_experience_row(item: Dict[str, Any]) -> List[str]:
    return [
        str(item.get("id", "")),
        str(item.get("company_name", "")),
        str(item.get("job_title", "")),
        str(item.get("employment_type", "")),
        str(item.get("location", "")),
        str(item.get("start_date", "")),
        str(item.get("end_date", "")),
        "TRUE" if item.get("is_current") else "FALSE",
        str(item.get("description", "")),
        json.dumps(item.get("technologies", [])),
        str(item.get("display_order", 100)),
        str(item.get("status", "published")),
        str(item.get("updated_at", "")),
    ]


def deserialize_experience_row(row: Dict[str, str]) -> Dict[str, Any]:
    status = str(row.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        status = "published"
    is_current = parse_bool(row.get("is_current", False))
    return {
        "id": str(row.get("id", "")).strip(),
        "company_name": str(row.get("company_name", "")).strip(),
        "job_title": str(row.get("job_title", "")).strip(),
        "employment_type": str(row.get("employment_type", "")).strip(),
        "location": str(row.get("location", "")).strip(),
        "start_date": str(row.get("start_date", "")).strip(),
        "end_date": "Present" if is_current else str(row.get("end_date", "")).strip(),
        "is_current": is_current,
        "description": str(row.get("description", "")).strip(),
        "technologies": parse_list(row.get("technologies")),
        "display_order": parse_int(row.get("display_order", 100), default=100),
        "status": status,
        "updated_at": str(row.get("updated_at", "")).strip(),
    }


class ExperienceService(BaseCollectionService):
    """Manages work and research experience records."""

    def __init__(self, sheets_client: GoogleSheetsClient, cache: CacheService):
        super().__init__(
            sheets_client=sheets_client,
            cache=cache,
            worksheet_name="Experience",
            headers=EXPERIENCE_HEADERS,
            cache_key="cms:experience",
            default_items=DEFAULT_EXPERIENCE,
            deserializer=deserialize_experience_row,
            serializer=serialize_experience_row,
            normalizer=normalize_experience,
            id_prefix="exp",
            public_statuses=("published",),
        )
