"""Project CMS service supporting full CRUD, ordering, search/filter, and safe public views."""

from __future__ import annotations

import copy
import logging
from typing import Any, Dict, List, Optional

from models.schemas import (
    PROJECTS_HEADERS,
    deserialize_project_row,
    normalize_category_slug,
    normalize_project,
    project_to_public_dict,
    serialize_project_row,
    slugify,
)
from services.cache_service import CacheService
from services.default_seed import DEFAULT_PROJECTS
from services.google_sheets import GoogleSheetsClient, SheetsServiceError

logger = logging.getLogger(__name__)


class ProjectService:
    """Manages portfolio projects stored in Google Sheets with safe public filtering."""

    CACHE_KEY = "cms:projects"

    def __init__(
        self,
        sheets_client: GoogleSheetsClient,
        cache: CacheService,
        worksheet_name: str = "Projects",
    ):
        self.sheets = sheets_client
        self.cache = cache
        self.worksheet_name = worksheet_name or "Projects"

    @staticmethod
    def _sort_projects(projects: List[Dict[str, Any]], sort_by: str = "order") -> List[Dict[str, Any]]:
        if sort_by == "title":
            return sorted(projects, key=lambda p: (not bool(p.get("pinned")), p.get("title", "").lower()))
        if sort_by == "updated":
            by_date = sorted(projects, key=lambda p: p.get("updated_at", ""), reverse=True)
            return sorted(by_date, key=lambda p: not bool(p.get("pinned")))
        if sort_by == "featured":
            return sorted(
                projects,
                key=lambda p: (
                    not bool(p.get("pinned")),
                    not bool(p.get("featured")),
                    int(p.get("sort_order", 100)),
                    p.get("title", "").lower(),
                ),
            )
        return sorted(
            projects,
            key=lambda p: (
                not bool(p.get("pinned")),
                int(p.get("sort_order", 100)),
                int(p["id"]) if str(p.get("id", "")).isdigit() else 999999,
                str(p.get("id", "")),
            ),
        )

    def _public_snapshot_from(self, projects: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        published = [p for p in self._sort_projects(projects) if p.get("status") == "published"]
        return [project_to_public_dict(p) for p in published]

    def get_cached_only(self) -> Optional[List[Dict[str, Any]]]:
        """Return cached projects immediately without calling Google Sheets, or None if cold."""
        cached = self.cache.get(self.CACHE_KEY)
        if cached is not None:
            return cached
        if not self.sheets.is_cms_configured():
            return self._sort_projects([normalize_project(p) for p in DEFAULT_PROJECTS])
        return None

    def ingest_raw_rows(self, raw_rows: List[Dict[str, str]]) -> List[Dict[str, Any]]:
        """Deserialize raw project rows, warm memory cache, and update public snapshot."""
        projects = [deserialize_project_row(r) for r in raw_rows if r.get("title") or r.get("id")]
        projects = self._sort_projects(projects)
        self.cache.set(self.CACHE_KEY, projects)
        self.cache.save_public_snapshot(self.CACHE_KEY, self._public_snapshot_from(projects))
        return projects

    def list_all(self, force_refresh: bool = False) -> tuple[List[Dict[str, Any]], Optional[str]]:
        """Return all projects (draft, published, archived) for admin use."""
        if force_refresh:
            self.cache.invalidate(self.CACHE_KEY)

        cached = self.cache.get(self.CACHE_KEY)
        if cached is not None:
            return cached, None

        if not self.sheets.is_cms_configured():
            defaults = self._sort_projects([normalize_project(p) for p in DEFAULT_PROJECTS])
            return defaults, "Google Sheets CMS is not configured."

        try:
            raw_rows = self.sheets.get_all_records(self.worksheet_name, PROJECTS_HEADERS)
            return self.ingest_raw_rows(raw_rows), None
        except SheetsServiceError as exc:
            logger.warning("Failed loading projects from Google Sheets: %s", exc)
            return [], str(exc)

    def filter_projects(
        self,
        projects: List[Dict[str, Any]],
        search: str = "",
        category: str = "",
        status: str = "",
        sort_by: str = "order",
    ) -> List[Dict[str, Any]]:
        """Filter and sort an already-loaded project list."""
        q = (search or "").strip().lower()
        cat = normalize_category_slug(category) if category and category != "all" else ""
        st = (status or "").strip().lower()

        filtered: List[Dict[str, Any]] = []
        for p in projects:
            if st and st != "all" and p.get("status") != st:
                continue
            if cat and cat not in p.get("categories", []) and p.get("category") != cat:
                continue
            if q:
                haystack = " ".join(
                    [
                        str(p.get("id", "")),
                        p.get("title", ""),
                        p.get("slug", ""),
                        p.get("short_description", ""),
                        " ".join(p.get("technologies", [])),
                    ]
                ).lower()
                if q not in haystack:
                    continue
            filtered.append(p)

        return self._sort_projects(filtered, sort_by=sort_by)

    def list_filtered_admin(
        self,
        search: str = "",
        category: str = "",
        status: str = "",
        sort_by: str = "order",
        force_refresh: bool = False,
    ) -> tuple[List[Dict[str, Any]], Optional[str]]:
        """Filter and sort projects for the admin dashboard."""
        projects, warning = self.list_all(force_refresh=force_refresh)
        return self.filter_projects(projects, search=search, category=category, status=status, sort_by=sort_by), warning

    @staticmethod
    def filter_and_sort_public(
        items: List[Dict[str, Any]],
        featured_only: bool = False,
        category: str = "",
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Filter and sort already-projected public projects."""
        public_items = list(items or [])
        if featured_only:
            public_items = [p for p in public_items if p.get("featured")]

        cat = normalize_category_slug(category) if category and category != "all" else ""
        if cat:
            public_items = [
                p for p in public_items if cat in p.get("categories", []) or p.get("category") == cat
            ]

        public_items = sorted(
            public_items,
            key=lambda p: (
                not bool(p.get("pinned")),
                int(p.get("sort_order", 100)),
                int(p["id"]) if str(p.get("id", "")).isdigit() else 999999,
                str(p.get("id", "")),
            ),
        )
        if limit is not None and limit > 0:
            public_items = public_items[:limit]

        return copy.deepcopy(public_items)

    def list_public(
        self,
        featured_only: bool = False,
        category: str = "",
        limit: Optional[int] = None,
    ) -> tuple[List[Dict[str, Any]], bool]:
        """Return strictly published projects in safe public projection.

        Returns (projects, is_fallback). Draft and archived projects are NEVER returned.
        """
        is_fallback = False
        public_items: List[Dict[str, Any]] = []

        if not self.sheets.is_cms_configured():
            snapshot = self.cache.load_public_snapshot(self.CACHE_KEY)
            if snapshot is not None:
                public_items = snapshot
            else:
                public_items = [
                    project_to_public_dict(normalize_project(p))
                    for p in DEFAULT_PROJECTS
                    if p.get("status") == "published"
                ]
            is_fallback = True
        else:
            projects, err = self.list_all()
            if err is None:
                public_items = self._public_snapshot_from(projects)
            else:
                is_fallback = True
                snapshot = self.cache.load_public_snapshot(self.CACHE_KEY)
                if snapshot is not None:
                    public_items = snapshot
                else:
                    public_items = [
                        project_to_public_dict(normalize_project(p))
                        for p in DEFAULT_PROJECTS
                        if p.get("status") == "published"
                    ]

        return self.filter_and_sort_public(
            public_items,
            featured_only=featured_only,
            category=category,
            limit=limit,
        ), is_fallback

    def get_public_by_slug(self, slug: str) -> Optional[Dict[str, Any]]:
        """Return a single published project by slug, or None."""
        target = slugify(slug)
        items, _ = self.list_public()
        for p in items:
            if p.get("slug") == target or str(p.get("id")) == str(slug):
                return p
        return None

    def get_by_id(self, project_id: str) -> Optional[Dict[str, Any]]:
        projects, _ = self.list_all()
        target = str(project_id).strip()
        for p in projects:
            if str(p.get("id", "")).strip() == target:
                return p
        return None

    @staticmethod
    def get_stats_from(projects: List[Dict[str, Any]], warning: Optional[str] = None) -> Dict[str, Any]:
        """Compute dashboard metrics from a given list of projects."""
        total = len(projects)
        published = sum(1 for p in projects if p.get("status") == "published")
        draft = sum(1 for p in projects if p.get("status") == "draft")
        archived = sum(1 for p in projects if p.get("status") == "archived")
        featured = sum(1 for p in projects if p.get("featured") and p.get("status") == "published")
        pinned = sum(1 for p in projects if p.get("pinned") and p.get("status") != "archived")
        updated_dates = [p.get("updated_at", "") for p in projects if p.get("updated_at")]
        last_updated = max(updated_dates) if updated_dates else "Not recorded yet"
        return {
            "total": total,
            "published": published,
            "draft": draft,
            "archived": archived,
            "featured": featured,
            "pinned": pinned,
            "last_updated": last_updated,
            "warning": warning,
        }

    def get_stats(self) -> Dict[str, Any]:
        """Return dashboard metrics across all projects."""
        projects, warning = self.list_all()
        return self.get_stats_from(projects, warning=warning)

    def _next_project_id(self, existing: List[Dict[str, Any]]) -> str:
        numeric_ids = [int(p["id"]) for p in existing if str(p.get("id", "")).isdigit()]
        if numeric_ids:
            return str(max(numeric_ids) + 1)
        existing_ids = {str(p.get("id", "")).strip() for p in existing}
        candidate_num = len(existing) + 1
        while str(candidate_num) in existing_ids:
            candidate_num += 1
        return str(candidate_num)

    def _ensure_unique_slug(self, slug: str, existing: List[Dict[str, Any]], exclude_id: str = "") -> str:
        taken = {
            p.get("slug", "")
            for p in existing
            if str(p.get("id", "")).strip() != str(exclude_id).strip()
        }
        if slug not in taken:
            return slug
        suffix = 2
        while f"{slug}-{suffix}" in taken:
            suffix += 1
        return f"{slug}-{suffix}"

    def create(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError(
                "Google Sheets is not configured. Set PROJECTS_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON to create projects."
            )
        projects, err = self.list_all(force_refresh=True)
        if err:
            raise SheetsServiceError(err)

        requested_id = str(payload.get("id", "")).strip()
        if requested_id and any(str(p.get("id", "")).strip() == requested_id for p in projects):
            raise ValueError(f"Duplicate Project ID '{requested_id}'. Please use a unique Project ID.")

        data = dict(payload)
        if not requested_id:
            data["id"] = self._next_project_id(projects)
        raw_order = data.get("sort_order", "")
        if raw_order is None or str(raw_order).strip() == "":
            requested_order = 1
        else:
            requested_order = max(1, int(float(str(raw_order).strip())))
        data["sort_order"] = requested_order

        normalized = normalize_project(data)
        normalized["slug"] = self._ensure_unique_slug(normalized["slug"], projects, exclude_id=normalized["id"])

        has_order_collision = any(
            int(p.get("sort_order", 100)) == requested_order
            for p in projects
        )
        if has_order_collision:
            shifted_projects: List[Dict[str, Any]] = []
            for p in projects:
                p_copy = dict(p)
                cur_order = int(p_copy.get("sort_order", 100))
                if cur_order >= requested_order:
                    p_copy["sort_order"] = cur_order + 1
                shifted_projects.append(normalize_project(p_copy, existing=p))
            updated_list = self._sort_projects(shifted_projects + [normalized])
            rows = [serialize_project_row(p) for p in updated_list]
            self.sheets.replace_all_rows(self.worksheet_name, PROJECTS_HEADERS, rows)
        else:
            self.sheets.append_record(self.worksheet_name, PROJECTS_HEADERS, serialize_project_row(normalized))
            updated_list = self._sort_projects(list(projects) + [normalized])

        self.cache.set(self.CACHE_KEY, updated_list)
        self.cache.save_public_snapshot(self.CACHE_KEY, self._public_snapshot_from(updated_list))
        return normalized

    def update(self, project_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError(
                "Google Sheets is not configured. Set PROJECTS_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON to update projects."
            )
        projects, err = self.list_all(force_refresh=True)
        if err:
            raise SheetsServiceError(err)

        target_id = str(project_id).strip()
        existing = next((p for p in projects if str(p.get("id", "")).strip() == target_id), None)
        if not existing:
            raise LookupError(f"Project '{project_id}' not found.")

        merged = dict(existing)
        merged.update(payload)
        merged["id"] = existing["id"]

        normalized = normalize_project(merged, existing=existing)
        normalized["slug"] = self._ensure_unique_slug(normalized["slug"], projects, exclude_id=existing["id"])

        ok = self.sheets.update_record_by_id(
            self.worksheet_name,
            PROJECTS_HEADERS,
            "id",
            existing["id"],
            serialize_project_row(normalized),
        )
        if not ok:
            raise LookupError(f"Project '{project_id}' could not be updated in Google Sheets.")

        updated_list = self._sort_projects(
            [normalized if str(p.get("id", "")).strip() == existing["id"] else p for p in projects]
        )
        self.cache.set(self.CACHE_KEY, updated_list)
        self.cache.save_public_snapshot(self.CACHE_KEY, self._public_snapshot_from(updated_list))
        return normalized

    def archive(self, project_id: str) -> Dict[str, Any]:
        return self.update(project_id, {"status": "archived", "featured": False, "pinned": False})

    def restore(self, project_id: str, target_status: str = "draft") -> Dict[str, Any]:
        status = target_status if target_status in ("draft", "published") else "draft"
        return self.update(project_id, {"status": status})

    def delete(self, project_id: str) -> Dict[str, Any]:
        """Permanently delete a project row from Google Sheets and update cache."""
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError(
                "Google Sheets is not configured. Set PROJECTS_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON to delete projects."
            )
        projects, err = self.list_all(force_refresh=True)
        if err:
            raise SheetsServiceError(err)

        target_id = str(project_id).strip()
        existing = next((p for p in projects if str(p.get("id", "")).strip() == target_id), None)
        if not existing:
            raise LookupError(f"Project '{project_id}' not found.")

        deleted = self.sheets.delete_record_by_id(
            self.worksheet_name,
            PROJECTS_HEADERS,
            "id",
            existing["id"],
        )
        if not deleted:
            raise LookupError(f"Project '{project_id}' could not be deleted from Google Sheets.")

        remaining = self._sort_projects([p for p in projects if str(p.get("id", "")).strip() != existing["id"]])
        self.cache.set(self.CACHE_KEY, remaining)
        self.cache.save_public_snapshot(self.CACHE_KEY, self._public_snapshot_from(remaining))
        return existing

    def update_order(self, ordered_ids: List[str]) -> List[Dict[str, Any]]:
        """Persist new sort_order for projects in a single worksheet replace."""
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError("Google Sheets is not configured.")
        projects, err = self.list_all(force_refresh=True)
        if err:
            raise SheetsServiceError(err)

        order_map = {str(pid).strip(): idx + 1 for idx, pid in enumerate(ordered_ids)}
        next_tail = len(order_map) + 1
        updated_projects: List[Dict[str, Any]] = []
        for p in projects:
            pid = str(p.get("id", "")).strip()
            p_copy = dict(p)
            if pid in order_map:
                p_copy["sort_order"] = order_map[pid]
            else:
                p_copy["sort_order"] = next_tail
                next_tail += 1
            updated_projects.append(normalize_project(p_copy, existing=p))

        updated_projects = self._sort_projects(updated_projects)
        rows = [serialize_project_row(p) for p in updated_projects]
        self.sheets.replace_all_rows(self.worksheet_name, PROJECTS_HEADERS, rows)
        self.cache.set(self.CACHE_KEY, updated_projects)
        self.cache.save_public_snapshot(self.CACHE_KEY, self._public_snapshot_from(updated_projects))
        return updated_projects

    def sync_all_to_sheet(self) -> int:
        """Ensure all 34 Projects columns (including video, shorts & case-study fields) and rows sync to Google Sheets."""
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError("Google Sheets is not configured.")
        projects, err = self.list_all(force_refresh=True)
        if err:
            raise SheetsServiceError(err)
        normalized_list = self._sort_projects([normalize_project(p, existing=p) for p in projects])
        rows = [serialize_project_row(p) for p in normalized_list]
        self.sheets.replace_all_rows(self.worksheet_name, PROJECTS_HEADERS, rows)
        self.cache.set(self.CACHE_KEY, normalized_list)
        self.cache.save_public_snapshot(self.CACHE_KEY, self._public_snapshot_from(normalized_list))
        return len(normalized_list)

    def seed_defaults(self, overwrite: bool = False) -> int:
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError("Google Sheets is not configured.")
        existing = self.sheets.get_all_records(self.worksheet_name, PROJECTS_HEADERS, create_if_missing=True)
        if existing and not overwrite:
            return 0
        if not DEFAULT_PROJECTS:
            return 0
        normalized_projects = [normalize_project(p) for p in DEFAULT_PROJECTS]
        rows = [serialize_project_row(p) for p in normalized_projects]
        self.sheets.replace_all_rows(self.worksheet_name, PROJECTS_HEADERS, rows)
        sorted_projects = self._sort_projects(normalized_projects)
        self.cache.set(self.CACHE_KEY, sorted_projects)
        self.cache.save_public_snapshot(self.CACHE_KEY, self._public_snapshot_from(sorted_projects))
        return len(rows)

    def _refresh_snapshot_safe(self) -> None:
        try:
            projects, err = self.list_all(force_refresh=True)
            if err is None:
                self.cache.save_public_snapshot(self.CACHE_KEY, self._public_snapshot_from(projects))
        except Exception:
            pass
