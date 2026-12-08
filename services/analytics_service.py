"""Visitor analytics and customer service requests reader/manager.

Reads from the Visitors and Contacts worksheets inside the single CMS Google Spreadsheet.
"""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any, Dict, List, Optional

from models.schemas import CONTACTS_HEADERS, VISITORS_HEADERS
from services.cache_service import CacheService
from services.google_sheets import GoogleSheetsClient, SheetsServiceError

logger = logging.getLogger(__name__)

VALID_REQUEST_STATUSES = ("New", "Contacted", "In Progress", "Resolved")


class AnalyticsService:
    """Reads daily visitor stats and customer contact/service requests from the single CMS spreadsheet."""

    VISITORS_CACHE_KEY = "analytics:visitors"
    REQUESTS_CACHE_KEY = "analytics:requests"

    def __init__(
        self,
        sheets_client: GoogleSheetsClient,
        cache: CacheService,
        visitors_worksheet: str = "Visitors",
        contacts_worksheet: str = "Contacts",
    ):
        self.sheets = sheets_client
        self.cache = cache
        self.visitors_worksheet = (visitors_worksheet or "Visitors").strip()
        self.contacts_worksheet = (contacts_worksheet or "Contacts").strip()

    @staticmethod
    def _today_str() -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def seed_worksheets(self) -> Dict[str, int]:
        """Ensure Visitors and Contacts worksheets exist with proper headers in the single spreadsheet."""
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError("Google Sheets is not configured.")
        self.sheets.ensure_worksheet(self.visitors_worksheet, VISITORS_HEADERS)
        self.sheets.ensure_worksheet(self.contacts_worksheet, CONTACTS_HEADERS)
        return {self.visitors_worksheet: 0, self.contacts_worksheet: 0}

    def get_cached_visitors(self) -> Optional[Dict[str, Any]]:
        cached = self.cache.get(self.VISITORS_CACHE_KEY)
        if cached is not None:
            return cached
        if not self.sheets.is_cms_configured():
            return self.get_visitor_stats()
        return None

    def get_cached_requests(
        self,
        search: str = "",
        service_filter: str = "",
        status_filter: str = "",
    ) -> Optional[Dict[str, Any]]:
        cached = self.cache.get(self.REQUESTS_CACHE_KEY)
        if cached is not None:
            return self._build_requests_payload(cached, search=search, service_filter=service_filter, status_filter=status_filter, error=None)
        if not self.sheets.is_cms_configured():
            return self._build_requests_payload([], search=search, service_filter=service_filter, status_filter=status_filter, error="Google Sheets CMS is not configured.")
        return None

    def get_visitor_stats(self, force_refresh: bool = False) -> Dict[str, Any]:
        """Return today's views, total views, and recent daily history from Visitors tab."""
        if force_refresh:
            self.cache.invalidate(self.VISITORS_CACHE_KEY)

        cached = self.cache.get(self.VISITORS_CACHE_KEY)
        if cached is not None:
            return cached

        today = self._today_str()
        fallback: Dict[str, Any] = {
            "today_views": 0,
            "total_views": 0,
            "avg_views": 0,
            "days_tracked": 0,
            "recent_days": [],
            "today": today,
            "error": None,
        }
        if not self.sheets.is_cms_configured():
            fallback["error"] = "Google Sheets CMS is not configured."
            return fallback

        try:
            rows = self.sheets.get_all_records(self.visitors_worksheet, VISITORS_HEADERS)
            daily_map: Dict[str, int] = {}
            for row in rows:
                d_val = str(row.get("Date") or row.get("date") or "").strip()
                v_raw = str(row.get("Views") or row.get("views") or "0").strip()
                if not d_val:
                    continue
                try:
                    views = int(float(v_raw or 0))
                except ValueError:
                    views = 0
                daily_map[d_val] = daily_map.get(d_val, 0) + views

            sorted_days = sorted(daily_map.items(), key=lambda kv: kv[0], reverse=True)
            recent: List[Dict[str, Any]] = []
            for d, v in sorted_days[:14]:
                short_label = d[5:] if len(d) >= 10 else d
                try:
                    short_label = datetime.strptime(d, "%Y-%m-%d").strftime("%d %b")
                except ValueError:
                    pass
                recent.append({"date": d, "short_date": short_label, "views": v})

            max_views = max((int(item["views"]) for item in recent), default=1) or 1
            for item in recent:
                v_num = int(item["views"])
                item["pct"] = max(10, int((v_num / max_views) * 100)) if v_num > 0 else 4

            total_views = sum(daily_map.values())
            days_tracked = len(daily_map)
            result = {
                "today_views": daily_map.get(today, 0),
                "total_views": total_views,
                "avg_views": round(total_views / days_tracked, 1) if days_tracked else 0,
                "days_tracked": days_tracked,
                "recent_days": recent,
                "today": today,
                "error": None,
            }
            self.cache.set(self.VISITORS_CACHE_KEY, result, ttl_seconds=60)
            return result
        except (SheetsServiceError, Exception) as exc:
            logger.warning("Unable to load visitor stats: %s", exc)
            fallback["error"] = str(exc)
            return fallback

    def get_service_requests(
        self,
        search: str = "",
        service_filter: str = "",
        status_filter: str = "",
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """Return parsed customer contact/service requests (newest first) + summary counts."""
        if force_refresh:
            self.cache.invalidate(self.REQUESTS_CACHE_KEY)

        cached = self.cache.get(self.REQUESTS_CACHE_KEY)
        if cached is not None:
            all_requests, error = cached, None
        else:
            all_requests, error = self._load_requests_from_sheet()
            if error is None:
                self.cache.set(self.REQUESTS_CACHE_KEY, all_requests, ttl_seconds=60)

        return self._build_requests_payload(
            all_requests,
            search=search,
            service_filter=service_filter,
            status_filter=status_filter,
            error=error,
        )

    def _build_requests_payload(
        self,
        all_requests: List[Dict[str, Any]],
        search: str = "",
        service_filter: str = "",
        status_filter: str = "",
        error: Optional[str] = None,
    ) -> Dict[str, Any]:
        today = self._today_str()
        total_count = len(all_requests)
        today_count = sum(1 for r in all_requests if today in r.get("timestamp", ""))
        service_inquiry_count = sum(
            1 for r in all_requests if (r.get("service") or "").lower() not in ("", "none")
        )
        new_count = sum(1 for r in all_requests if r.get("status", "New") == "New")
        services_present = sorted({r.get("service", "") for r in all_requests if r.get("service")})

        q = (search or "").strip().lower()
        srv_f = (service_filter or "").strip().lower()
        st_f = (status_filter or "").strip().lower()

        filtered: List[Dict[str, Any]] = []
        for req in all_requests:
            if srv_f and srv_f != "all" and (req.get("service") or "").lower() != srv_f:
                continue
            if st_f and st_f != "all" and (req.get("status") or "New").lower() != st_f:
                continue
            if q:
                hay = " ".join(
                    [
                        req.get("name", ""),
                        req.get("email", ""),
                        req.get("service", ""),
                        req.get("mobile", ""),
                        req.get("message", ""),
                        req.get("city", ""),
                        req.get("country", ""),
                    ]
                ).lower()
                if q not in hay:
                    continue
            filtered.append(req)

        return {
            "requests": filtered,
            "total_count": total_count,
            "today_count": today_count,
            "service_inquiry_count": service_inquiry_count,
            "new_count": new_count,
            "services_present": services_present,
            "error": error,
        }

    def _load_requests_from_sheet(self) -> tuple[List[Dict[str, Any]], Optional[str]]:
        if not self.sheets.is_cms_configured():
            return [], "Google Sheets CMS is not configured."

        try:
            ws = self.sheets.ensure_worksheet(self.contacts_worksheet, CONTACTS_HEADERS)
            rows = ws.get_all_values()
            if not rows:
                return [], None

            first_row = [c.strip().lower() for c in rows[0]]
            has_header = any(k in first_row for k in ("timestamp", "name", "email", "service", "message"))
            data_rows = rows[1:] if has_header else rows
            start_row_num = 2 if has_header else 1

            def col_idx(name: str, default: int) -> int:
                if has_header and name in first_row:
                    return first_row.index(name)
                return default

            idx_ts = col_idx("timestamp", 0)
            idx_name = col_idx("name", 1)
            idx_email = col_idx("email", 2)
            idx_service = col_idx("service", 3)
            idx_mobile = col_idx("mobile", 4)
            idx_msg = col_idx("message", 5)
            idx_ip = col_idx("ip", 6)
            idx_city = col_idx("city", 7)
            idx_country = col_idx("country", 8)
            idx_sent = col_idx("email sent", 9)
            idx_status = first_row.index("status") if (has_header and "status" in first_row) else 10

            parsed: List[Dict[str, Any]] = []
            for offset, row in enumerate(data_rows):
                if not any(str(c).strip() for c in row):
                    continue

                def cell(i: int) -> str:
                    return row[i].strip() if 0 <= i < len(row) else ""

                status_val = cell(idx_status) or "New"
                if status_val not in VALID_REQUEST_STATUSES:
                    status_val = "New"

                parsed.append(
                    {
                        "row_index": start_row_num + offset,
                        "timestamp": cell(idx_ts),
                        "name": cell(idx_name) or "Visitor",
                        "email": cell(idx_email),
                        "service": cell(idx_service) or "General",
                        "mobile": cell(idx_mobile),
                        "message": cell(idx_msg),
                        "ip": cell(idx_ip),
                        "city": cell(idx_city),
                        "country": cell(idx_country),
                        "email_sent": cell(idx_sent) or "Yes",
                        "status": status_val,
                    }
                )

            parsed.reverse()
            return parsed, None
        except (SheetsServiceError, Exception) as exc:
            logger.warning("Unable to load service requests: %s", exc)
            return [], str(exc)

    def update_request_status(self, row_index: int, new_status: str) -> Dict[str, Any]:
        """Update request status column in Contacts worksheet."""
        cleaned = (new_status or "").strip()
        if cleaned not in VALID_REQUEST_STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(VALID_REQUEST_STATUSES)}.")
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError("Google Sheets CMS is not configured.")

        ws = self.sheets.ensure_worksheet(self.contacts_worksheet, CONTACTS_HEADERS)
        rows = ws.get_all_values()
        if not rows or row_index < 1 or row_index > len(rows):
            raise LookupError("Service request row not found.")

        first_row = [c.strip().lower() for c in rows[0]]
        has_header = any(k in first_row for k in ("timestamp", "name", "email", "service", "message"))
        if has_header:
            if "status" in first_row:
                status_col = first_row.index("status") + 1
            else:
                status_col = max(len(rows[0]) + 1, 11)
                ws.update_cell(1, status_col, "Status")
        else:
            status_col = 11

        ws.update_cell(row_index, status_col, cleaned)
        self.cache.invalidate(self.REQUESTS_CACHE_KEY)
        return {"row_index": row_index, "status": cleaned}

    def delete_request(self, row_index: int) -> Dict[str, Any]:
        """Permanently delete a service request row from the Contacts worksheet."""
        if not self.sheets.is_cms_configured():
            raise SheetsServiceError("Google Sheets CMS is not configured.")

        ws = self.sheets.ensure_worksheet(self.contacts_worksheet, CONTACTS_HEADERS)
        rows = ws.get_all_values()
        if not rows or row_index < 1 or row_index > len(rows):
            raise LookupError("Service request row not found.")

        first_row = [c.strip().lower() for c in rows[0]]
        has_header = any(k in first_row for k in ("timestamp", "name", "email", "service", "message"))
        if has_header and row_index == 1:
            raise ValueError("Cannot delete worksheet header row.")

        ws.delete_rows(row_index)
        self.cache.invalidate(self.REQUESTS_CACHE_KEY)
        return {"deleted_row_index": row_index}
