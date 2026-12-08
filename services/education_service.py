"""Education CMS service."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from models.schemas import (
    EDUCATION_HEADERS,
    VALID_ITEM_STATUSES,
    parse_int,
    utc_now_iso,
)
from services.base_cms_service import BaseCollectionService
from services.cache_service import CacheService
from services.default_seed import DEFAULT_EDUCATION
from services.google_sheets import GoogleSheetsClient


def normalize_education(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    degree = str(data.get("degree", "")).strip()
    institution = str(data.get("institution", "")).strip()
    if not degree or not institution:
        raise ValueError("Degree / Program and Institution name are required.")

    status = str(data.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        raise ValueError("Education status must be published, draft, or archived.")

    return {
        "id": str(data.get("id", "")).strip(),
        "degree": degree,
        "institution": institution,
        "field_of_study": str(data.get("field_of_study", "")).strip(),
        "start_date": str(data.get("start_date", "")).strip(),
        "end_date": str(data.get("end_date", "")).strip(),
        "grade_or_score": str(data.get("grade_or_score", "")).strip(),
        "description": str(data.get("description", "")).strip(),
        "display_order": parse_int(data.get("display_order", 100), default=100),
        "status": status,
        "updated_at": utc_now_iso(),
    }


def serialize_education_row(item: Dict[str, Any]) -> List[str]:
    return [
        str(item.get("id", "")),
        str(item.get("degree", "")),
        str(item.get("institution", "")),
        str(item.get("field_of_study", "")),
        str(item.get("start_date", "")),
        str(item.get("end_date", "")),
        str(item.get("grade_or_score", "")),
        str(item.get("description", "")),
        str(item.get("display_order", 100)),
        str(item.get("status", "published")),
        str(item.get("updated_at", "")),
    ]


def deserialize_education_row(row: Dict[str, str]) -> Dict[str, Any]:
    status = str(row.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        status = "published"
    return {
        "id": str(row.get("id", "")).strip(),
        "degree": str(row.get("degree", "")).strip(),
        "institution": str(row.get("institution", "")).strip(),
        "field_of_study": str(row.get("field_of_study", "")).strip(),
        "start_date": str(row.get("start_date", "")).strip(),
        "end_date": str(row.get("end_date", "")).strip(),
        "grade_or_score": str(row.get("grade_or_score", "")).strip(),
        "description": str(row.get("description", "")).strip(),
        "display_order": parse_int(row.get("display_order", 100), default=100),
        "status": status,
        "updated_at": str(row.get("updated_at", "")).strip(),
    }


class EducationService(BaseCollectionService):
    """Manages education records displayed on the portfolio Resume section."""

    def __init__(self, sheets_client: GoogleSheetsClient, cache: CacheService):
        super().__init__(
            sheets_client=sheets_client,
            cache=cache,
            worksheet_name="Education",
            headers=EDUCATION_HEADERS,
            cache_key="cms:education",
            default_items=DEFAULT_EDUCATION,
            deserializer=deserialize_education_row,
            serializer=serialize_education_row,
            normalizer=normalize_education,
            id_prefix="edu",
            public_statuses=("published",),
        )
