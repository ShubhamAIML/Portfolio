"""Base repository abstractions over Google Sheets + CacheService.

Designed so Google Sheets can be replaced with PostgreSQL or Supabase
without rewriting routes or business logic.
"""

from __future__ import annotations

import copy
import logging
from typing import Any, Callable, Dict, List, Optional
import uuid

from services.cache_service import CacheService
from services.google_sheets import GoogleSheetsClient, SheetsServiceError

logger = logging.getLogger(__name__)


class BaseCollectionService:
    """Generic CRUD + caching + fallback service for tabular CMS collections."""

    def __init__(
        self,
        sheets_client: GoogleSheetsClient,
        cache: CacheService,
        worksheet_name: str,
        headers: List[str],
        cache_key: str,
        default_items: List[Dict[str, Any]],
        deserializer: Callable[[Dict[str, str]], Dict[str, Any]],
        serializer: Callable[[Dict[str, Any]], List[str]],
        normalizer: Callable[[Dict[str, Any], Optional[Dict[str, Any]]], Dict[str, Any]],
        id_prefix: str = "item",
        public_statuses: tuple[str, ...] = ("published",),
    ):
        self.sheets = sheets_client
        self.cache = cache
        self.worksheet_name = worksheet_name
        self.headers = headers
        self.cache_key = cache_key
        self.default_items = default_items
        self.deserializer = deserializer
        self.serializer = serializer
        self.normalizer = normalizer
        self.id_prefix = id_prefix
        self.public_statuses = public_statuses

    def _sort_items(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return sorted(
            items,
            key=lambda x: (int(x.get("display_order", x.get("sort_order", 100))), str(x.get("id", ""))),
        )

    def _filter_public(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [
            copy.deepcopy(item)
            for item in self._sort_items(items)
            if str(item.get("status", "")).lower() in self.public_statuses
        ]

    def get_cached_only(self) -> Optional[List[Dict[str, Any]]]:
        """Return cached items immediately without touching Google Sheets, or None if cold."""
        cached = self.cache.get(self.cache_key)
        if cached is not None:
            return cached
        if not self.sheets.is_cms_configured():
            return self._sort_items(copy.deepcopy(self.default_items))
        return None

    def ingest_raw_rows(self, raw_rows: List[Dict[str, str]]) -> List[Dict[str, Any]]:
        """Deserialize raw sheet rows, warm memory cache, and update public snapshot."""
        items = [self.deserializer(r) for r in raw_rows if any(str(v).strip() for v in r.values())]
        items = self._sort_items(items)
        self.cache.set(self.cache_key, items)
        self.cache.save_public_snapshot(self.cache_key, self._filter_public(items))
        return items

    def list_all(self, force_refresh: bool = False) -> tuple[List[Dict[str, Any]], Optional[str]]:
        """Return (items, warning_message). Admin view: includes draft/archived."""
        if force_refresh:
            self.cache.invalidate(self.cache_key)

        cached = self.cache.get(self.cache_key)
        if cached is not None:
            return cached, None

        if not self.sheets.is_cms_configured():
            defaults = self._sort_items(copy.deepcopy(self.default_items))
            return defaults, "Google Sheets CMS is not configured."

        try:
            raw_rows = self.sheets.get_all_records(self.worksheet_name, self.headers)
            return self.ingest_raw_rows(raw_rows), None
        except SheetsServiceError as exc:
            logger.warning("Sheets unavailable for %s: %s", self.worksheet_name, exc)
            return [], str(exc)

    def list_public(self) -> List[Dict[str, Any]]:
        """Return only published/active items from Sheets, using runtime snapshot only on Sheets errors."""
        if not self.sheets.is_cms_configured():
            snapshot = self.cache.load_public_snapshot(self.cache_key)
            if snapshot is not None:
                return self._filter_public(snapshot)
            return self._filter_public(self.default_items)

        items, err = self.list_all()
        if err is None:
            return self._filter_public(items)

        snapshot = self.cache.load_public_snapshot(self.cache_key)
        if snapshot is not None:
            return self._filter_public(snapshot)
        return self._filter_public(self.default_items)

    def get_by_id(self, item_id: str) -> Optional[Dict[str, Any]]:
        items, _ = self.list_all()
        target = str(item_id).strip()
        for item in items:
            if str(item.get("id", "")).strip() == target:
                return item
        return None

    def _next_id(self, existing: List[Dict[str, Any]]) -> str:
        existing_ids = {str(i.get("id", "")).strip() for i in existing}
        counter = len(existing) + 1
        while True:
            candidate = f"{self.id_prefix}-{counter}"
            if candidate not in existing_ids:
                return candidate
            counter += 1
        return f"{self.id_prefix}-{uuid.uuid4().hex[:8]}"

    def create(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError(
                "Google Sheets is not configured. Set PROJECTS_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON to save changes."
            )
        items, err = self.list_all(force_refresh=True)
        if err:
            raise SheetsServiceError(err)

        requested_id = str(payload.get("id", "")).strip()
        if requested_id and any(str(i.get("id", "")).strip() == requested_id for i in items):
            raise ValueError(f"Duplicate ID '{requested_id}'. Please use a unique ID.")

        item_data = dict(payload)
        if not requested_id:
            item_data["id"] = self._next_id(items)

        normalized = self.normalizer(item_data, None)
        self.sheets.append_record(self.worksheet_name, self.headers, self.serializer(normalized))
        updated_list = self._sort_items(list(items) + [normalized])
        self.cache.set(self.cache_key, updated_list)
        self.cache.save_public_snapshot(self.cache_key, self._filter_public(updated_list))
        return normalized

    def update(self, item_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError(
                "Google Sheets is not configured. Set PROJECTS_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON to save changes."
            )
        items, err = self.list_all(force_refresh=True)
        if err:
            raise SheetsServiceError(err)

        existing = next((i for i in items if str(i.get("id", "")).strip() == str(item_id).strip()), None)
        if not existing:
            raise LookupError(f"Record '{item_id}' not found in {self.worksheet_name}.")

        merged = dict(existing)
        merged.update(payload)
        merged["id"] = existing["id"]
        normalized = self.normalizer(merged, existing)

        updated = self.sheets.update_record_by_id(
            self.worksheet_name,
            self.headers,
            "id",
            existing["id"],
            self.serializer(normalized),
        )
        if not updated:
            raise LookupError(f"Record '{item_id}' could not be located in {self.worksheet_name}.")

        updated_list = self._sort_items(
            [normalized if str(i.get("id", "")).strip() == existing["id"] else i for i in items]
        )
        self.cache.set(self.cache_key, updated_list)
        self.cache.save_public_snapshot(self.cache_key, self._filter_public(updated_list))
        return normalized

    def archive(self, item_id: str) -> Dict[str, Any]:
        return self.update(item_id, {"status": "archived"})

    def restore(self, item_id: str, target_status: str = "published") -> Dict[str, Any]:
        return self.update(item_id, {"status": target_status})

    def delete(self, item_id: str) -> Dict[str, Any]:
        """Permanently delete a record from Google Sheets and update cache."""
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError(
                "Google Sheets is not configured. Set PROJECTS_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON to delete items."
            )
        items, err = self.list_all(force_refresh=True)
        if err:
            raise SheetsServiceError(err)

        target_id = str(item_id).strip()
        existing = next((i for i in items if str(i.get("id", "")).strip() == target_id), None)
        if not existing:
            raise LookupError(f"Record '{item_id}' not found in {self.worksheet_name}.")

        deleted = self.sheets.delete_record_by_id(
            self.worksheet_name,
            self.headers,
            "id",
            existing["id"],
        )
        if not deleted:
            raise LookupError(f"Record '{item_id}' could not be deleted from {self.worksheet_name}.")

        remaining = self._sort_items([i for i in items if str(i.get("id", "")).strip() != existing["id"]])
        self.cache.set(self.cache_key, remaining)
        self.cache.save_public_snapshot(self.cache_key, self._filter_public(remaining))
        return existing

    def update_order(self, ordered_ids: List[str]) -> List[Dict[str, Any]]:
        """Persist new display_order for items in a single worksheet replace."""
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError("Google Sheets is not configured.")
        items, err = self.list_all(force_refresh=True)
        if err:
            raise SheetsServiceError(err)

        order_map = {str(item_id).strip(): idx + 1 for idx, item_id in enumerate(ordered_ids)}
        next_tail = len(order_map) + 1
        updated_items: List[Dict[str, Any]] = []
        for item in items:
            iid = str(item.get("id", "")).strip()
            copy_item = dict(item)
            if iid in order_map:
                copy_item["display_order"] = order_map[iid]
            else:
                copy_item["display_order"] = next_tail
                next_tail += 1
            updated_items.append(self.normalizer(copy_item, item))

        updated_items = self._sort_items(updated_items)
        rows = [self.serializer(i) for i in updated_items]
        self.sheets.replace_all_rows(self.worksheet_name, self.headers, rows)
        self.cache.set(self.cache_key, updated_items)
        self.cache.save_public_snapshot(self.cache_key, self._filter_public(updated_items))
        return updated_items

    def seed_defaults(self, overwrite: bool = False) -> int:
        """Ensure Google Sheets worksheet headers exist and populate defaults if any are defined."""
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError("Google Sheets is not configured.")
        existing = self.sheets.get_all_records(self.worksheet_name, self.headers, create_if_missing=True)
        if existing and not overwrite:
            return 0
        if not self.default_items:
            return 0
        normalized_items = [self.normalizer(item, None) for item in self.default_items]
        normalized_rows = [self.serializer(item) for item in normalized_items]
        self.sheets.replace_all_rows(self.worksheet_name, self.headers, normalized_rows)
        sorted_items = self._sort_items(normalized_items)
        self.cache.set(self.cache_key, sorted_items)
        self.cache.save_public_snapshot(self.cache_key, self._filter_public(sorted_items))
        return len(normalized_rows)

    def _refresh_public_snapshot_safe(self) -> None:
        try:
            items, err = self.list_all(force_refresh=True)
            if err is None:
                self.cache.save_public_snapshot(self.cache_key, self._filter_public(items))
        except Exception:
            pass


class BaseSingletonService:
    """Service for single-row CMS sections like Profile and Settings."""

    def __init__(
        self,
        sheets_client: GoogleSheetsClient,
        cache: CacheService,
        worksheet_name: str,
        headers: List[str],
        cache_key: str,
        singleton_key: str,
        default_data: Dict[str, Any],
        deserializer: Callable[[Dict[str, str]], Dict[str, Any]],
        serializer: Callable[[Dict[str, Any]], List[str]],
        normalizer: Callable[[Dict[str, Any], Optional[Dict[str, Any]]], Dict[str, Any]],
    ):
        self.sheets = sheets_client
        self.cache = cache
        self.worksheet_name = worksheet_name
        self.headers = headers
        self.cache_key = cache_key
        self.singleton_key = singleton_key
        self.default_data = default_data
        self.deserializer = deserializer
        self.serializer = serializer
        self.normalizer = normalizer

    def get_cached_only(self) -> Optional[Dict[str, Any]]:
        """Return cached singleton immediately without touching Google Sheets, or None if cold."""
        cached = self.cache.get(self.cache_key)
        if cached is not None:
            return cached
        if not self.sheets.is_cms_configured():
            return copy.deepcopy(self.default_data)
        return None

    def ingest_raw_rows(self, rows: List[Dict[str, str]]) -> Dict[str, Any]:
        """Deserialize singleton row, warm memory cache, and update public snapshot."""
        match = next(
            (r for r in rows if str(r.get("key", "")).strip() == self.singleton_key),
            rows[0] if rows else None,
        )
        if match:
            data = self.deserializer(match)
            self.cache.set(self.cache_key, data)
            self.cache.save_public_snapshot(self.cache_key, data)
            return data
        fallback = copy.deepcopy(self.default_data)
        self.cache.set(self.cache_key, fallback)
        return fallback

    def get(self, force_refresh: bool = False) -> tuple[Dict[str, Any], Optional[str]]:
        if force_refresh:
            self.cache.invalidate(self.cache_key)

        cached = self.cache.get(self.cache_key)
        if cached is not None:
            return cached, None

        if not self.sheets.is_cms_configured():
            return copy.deepcopy(self.default_data), "Google Sheets CMS is not configured."

        try:
            rows = self.sheets.get_all_records(self.worksheet_name, self.headers)
            return self.ingest_raw_rows(rows), None
        except SheetsServiceError as exc:
            logger.warning("Sheets unavailable for %s: %s", self.worksheet_name, exc)
            snapshot = self.cache.load_public_snapshot(self.cache_key)
            if snapshot is not None:
                return snapshot, str(exc)
            return copy.deepcopy(self.default_data), str(exc)

    def get_public(self) -> Dict[str, Any]:
        data, _ = self.get()
        return data

    def save(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError(
                "Google Sheets is not configured. Set PROJECTS_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON to save changes."
            )
        current, _ = self.get(force_refresh=True)
        merged = dict(current)
        merged.update(payload)
        merged["key"] = self.singleton_key
        normalized = self.normalizer(merged, current)
        self.sheets.upsert_singleton(
            self.worksheet_name,
            self.headers,
            "key",
            self.singleton_key,
            self.serializer(normalized),
        )
        self.cache.invalidate(self.cache_key)
        self.cache.set(self.cache_key, normalized)
        self.cache.save_public_snapshot(self.cache_key, normalized)
        return normalized

    def seed_default(self, overwrite: bool = False) -> int:
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError("Google Sheets is not configured.")
        existing = self.sheets.get_all_records(self.worksheet_name, self.headers, create_if_missing=True)
        if existing and not overwrite:
            return 0
        try:
            normalized = self.normalizer(copy.deepcopy(self.default_data), None)
        except ValueError:
            return 0
        self.sheets.upsert_singleton(
            self.worksheet_name,
            self.headers,
            "key",
            self.singleton_key,
            self.serializer(normalized),
        )
        self.cache.invalidate(self.cache_key)
        self.cache.save_public_snapshot(self.cache_key, normalized)
        return 1
