"""Site settings CMS service (never stores secrets or passwords in Google Sheets)."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from models.schemas import (
    SETTINGS_HEADERS,
    normalize_url,
    parse_bool,
    parse_int,
    utc_now_iso,
)
from services.base_cms_service import BaseSingletonService
from services.cache_service import CacheService
from services.default_seed import DEFAULT_SETTINGS
from services.google_sheets import GoogleSheetsClient


def _parse_social_dict(value: Any) -> Dict[str, str]:
    if isinstance(value, dict):
        return {str(k).strip(): str(v).strip() for k, v in value.items() if str(k).strip()}
    raw = str(value or "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return _parse_social_dict(parsed)
    except json.JSONDecodeError:
        pass
    return {}


def normalize_settings(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    site_title = str(data.get("site_title", "")).strip() or "Portfolio"
    socials = _parse_social_dict(data.get("social_links"))
    for key, url in list(socials.items()):
        socials[key] = normalize_url(url, f"{key} URL", allow_relative=False)

    limit = max(1, min(24, parse_int(data.get("default_project_limit", 3), default=3)))

    return {
        "key": "site_settings",
        "site_title": site_title,
        "site_description": str(data.get("site_description", "")).strip(),
        "contact_email": str(data.get("contact_email", "")).strip(),
        "social_links": socials,
        "default_project_limit": limit,
        "maintenance_mode": parse_bool(data.get("maintenance_mode", False)),
        "updated_at": utc_now_iso(),
    }


def serialize_settings_row(settings: Dict[str, Any]) -> List[str]:
    return [
        str(settings.get("key", "site_settings")),
        str(settings.get("site_title", "")),
        str(settings.get("site_description", "")),
        str(settings.get("contact_email", "")),
        json.dumps(settings.get("social_links", {})),
        str(settings.get("default_project_limit", 3)),
        "TRUE" if settings.get("maintenance_mode") else "FALSE",
        str(settings.get("updated_at", "")),
    ]


def deserialize_settings_row(row: Dict[str, str]) -> Dict[str, Any]:
    return {
        "key": str(row.get("key", "site_settings")).strip() or "site_settings",
        "site_title": str(row.get("site_title", "")).strip() or "Portfolio",
        "site_description": str(row.get("site_description", "")).strip(),
        "contact_email": str(row.get("contact_email", "")).strip(),
        "social_links": _parse_social_dict(row.get("social_links", "")),
        "default_project_limit": max(1, min(24, parse_int(row.get("default_project_limit", 3), default=3))),
        "maintenance_mode": parse_bool(row.get("maintenance_mode", False)),
        "updated_at": str(row.get("updated_at", "")).strip(),
    }


class SettingsService(BaseSingletonService):
    """Manages non-secret site settings stored in Google Sheets Settings worksheet."""

    def __init__(self, sheets_client: GoogleSheetsClient, cache: CacheService):
        super().__init__(
            sheets_client=sheets_client,
            cache=cache,
            worksheet_name="Settings",
            headers=SETTINGS_HEADERS,
            cache_key="cms:settings",
            singleton_key="site_settings",
            default_data=DEFAULT_SETTINGS,
            deserializer=deserialize_settings_row,
            serializer=serialize_settings_row,
            normalizer=normalize_settings,
        )
