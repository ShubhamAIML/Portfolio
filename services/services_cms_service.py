"""Services section CMS service."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from models.schemas import (
    SERVICES_HEADERS,
    VALID_SERVICE_STATUSES,
    parse_int,
    parse_list,
    utc_now_iso,
)
from services.base_cms_service import BaseCollectionService
from services.cache_service import CacheService
from services.default_seed import DEFAULT_SERVICES
from services.google_sheets import GoogleSheetsClient


def normalize_service(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    title = str(data.get("title", "")).strip()
    if not title:
        raise ValueError("Service title is required.")
    status = str(data.get("status", "active")).strip().lower()
    if status not in VALID_SERVICE_STATUSES:
        raise ValueError("Service status must be active, inactive, or archived.")
    return {
        "id": str(data.get("id", "")).strip(),
        "title": title,
        "description": str(data.get("description", "")).strip(),
        "icon": str(data.get("icon", "")).strip() or "fas fa-cogs",
        "features": parse_list(data.get("features")),
        "starting_price": str(data.get("starting_price", "")).strip(),
        "currency": str(data.get("currency", "$")).strip() or "$",
        "display_order": parse_int(data.get("display_order", 100), default=100),
        "status": status,
        "updated_at": utc_now_iso(),
    }


def serialize_service_row(item: Dict[str, Any]) -> List[str]:
    return [
        str(item.get("id", "")),
        str(item.get("title", "")),
        str(item.get("description", "")),
        str(item.get("icon", "")),
        json.dumps(item.get("features", [])),
        str(item.get("starting_price", "")),
        str(item.get("currency", "$")),
        str(item.get("display_order", 100)),
        str(item.get("status", "active")),
        str(item.get("updated_at", "")),
    ]


def deserialize_service_row(row: Dict[str, str]) -> Dict[str, Any]:
    status = str(row.get("status", "active")).strip().lower()
    if status not in VALID_SERVICE_STATUSES:
        status = "active"
    return {
        "id": str(row.get("id", "")).strip(),
        "title": str(row.get("title", "")).strip(),
        "description": str(row.get("description", "")).strip(),
        "icon": str(row.get("icon", "")).strip() or "fas fa-cogs",
        "features": parse_list(row.get("features")),
        "starting_price": str(row.get("starting_price", "")).strip(),
        "currency": str(row.get("currency", "$")).strip() or "$",
        "display_order": parse_int(row.get("display_order", 100), default=100),
        "status": status,
        "updated_at": str(row.get("updated_at", "")).strip(),
    }


class ServicesCmsService(BaseCollectionService):
    """Manages offered services displayed on the portfolio and contact dropdown."""

    def __init__(self, sheets_client: GoogleSheetsClient, cache: CacheService):
        super().__init__(
            sheets_client=sheets_client,
            cache=cache,
            worksheet_name="Services",
            headers=SERVICES_HEADERS,
            cache_key="cms:services",
            default_items=DEFAULT_SERVICES,
            deserializer=deserialize_service_row,
            serializer=serialize_service_row,
            normalizer=normalize_service,
            id_prefix="srv",
            public_statuses=("active",),
        )
