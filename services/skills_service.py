"""Skills CMS service with category grouping and ordering."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Dict, List, Optional

from models.schemas import (
    SKILLS_HEADERS,
    VALID_ITEM_STATUSES,
    guess_tech_icon,
    parse_int,
    utc_now_iso,
)
from services.base_cms_service import BaseCollectionService
from services.cache_service import CacheService
from services.default_seed import DEFAULT_SKILLS
from services.google_sheets import GoogleSheetsClient


def normalize_skill(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    name = str(data.get("name", "")).strip()
    if not name:
        raise ValueError("Skill name is required.")
    category = str(data.get("category", "")).strip() or "Machine Learning"
    proficiency = max(1, min(100, parse_int(data.get("proficiency", 80), default=80)))
    icon = str(data.get("icon", "")).strip() or guess_tech_icon(name)
    display_order = parse_int(data.get("display_order", 100), default=100)
    status = str(data.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        raise ValueError("Skill status must be published, draft, or archived.")
    return {
        "id": str(data.get("id", "")).strip(),
        "name": name,
        "category": category,
        "proficiency": proficiency,
        "icon": icon,
        "display_order": display_order,
        "status": status,
        "updated_at": utc_now_iso(),
    }


def serialize_skill_row(skill: Dict[str, Any]) -> List[str]:
    return [
        str(skill.get("id", "")),
        str(skill.get("name", "")),
        str(skill.get("category", "")),
        str(skill.get("proficiency", 80)),
        str(skill.get("icon", "")),
        str(skill.get("display_order", 100)),
        str(skill.get("status", "published")),
        str(skill.get("updated_at", "")),
    ]


def deserialize_skill_row(row: Dict[str, str]) -> Dict[str, Any]:
    name = str(row.get("name", "")).strip()
    status = str(row.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        status = "published"
    return {
        "id": str(row.get("id", "")).strip(),
        "name": name,
        "category": str(row.get("category", "")).strip() or "Machine Learning",
        "proficiency": max(1, min(100, parse_int(row.get("proficiency", 80), default=80))),
        "icon": str(row.get("icon", "")).strip() or guess_tech_icon(name),
        "display_order": parse_int(row.get("display_order", 100), default=100),
        "status": status,
        "updated_at": str(row.get("updated_at", "")).strip(),
    }


class SkillsService(BaseCollectionService):
    """Manages technical skills and category grouping."""

    def __init__(self, sheets_client: GoogleSheetsClient, cache: CacheService):
        super().__init__(
            sheets_client=sheets_client,
            cache=cache,
            worksheet_name="Skills",
            headers=SKILLS_HEADERS,
            cache_key="cms:skills",
            default_items=DEFAULT_SKILLS,
            deserializer=deserialize_skill_row,
            serializer=serialize_skill_row,
            normalizer=normalize_skill,
            id_prefix="skill",
            public_statuses=("published",),
        )

    def grouped_public(self) -> Dict[str, List[Dict[str, Any]]]:
        grouped: Dict[str, List[Dict[str, Any]]] = OrderedDict()
        for skill in self.list_public():
            cat = skill.get("category") or "Other"
            grouped.setdefault(cat, []).append(skill)
        return grouped
