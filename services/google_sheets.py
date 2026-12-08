"""Reusable Google Sheets client and repository layer for ShubCodeX CMS."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import logging
import os
import threading
from typing import Any, Dict, List, Optional

from google.auth.exceptions import GoogleAuthError
from google.oauth2.service_account import Credentials
import gspread
from gspread.exceptions import APIError, GSpreadException, SpreadsheetNotFound, WorksheetNotFound

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/drive",
]


class SheetsServiceError(Exception):
    """Controlled exception raised when Google Sheets is unavailable or misconfigured."""


def _col_letter(col_idx: int) -> str:
    """Convert 1-based column index to A1 column letters (1 -> A, 27 -> AA)."""
    letters = []
    idx = col_idx
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


class GoogleSheetsClient:
    """Thread-safe Google Sheets adapter isolated behind a clean service interface."""

    def __init__(
        self,
        spreadsheet_id: str = "",
        service_account_json: str = "",
        legacy_creds_file: str = "creds.json",
        timeout_seconds: int = 15,
    ):
        self.spreadsheet_id = (spreadsheet_id or "").strip()
        self.service_account_json = (service_account_json or "").strip()
        self.legacy_creds_file = legacy_creds_file
        self.timeout_seconds = max(3, int(timeout_seconds))
        self._lock = threading.RLock()
        self._client: Optional[gspread.Client] = None
        self._spreadsheets: Dict[str, tuple[float, gspread.Spreadsheet]] = {}
        self._worksheet_titles: Dict[str, list[str]] = {}
        self._last_status_ts: float = 0.0
        self._service_account_email: str = ""
        self._last_status: Dict[str, Any] = {
            "connected": False,
            "status": "unknown",
            "message": "Not checked yet.",
            "service_account_email": "",
            "worksheets": [],
            "checked_at": "",
        }

    def _load_service_account_info(self) -> Optional[Dict[str, Any]]:
        """Load service account JSON from env var (raw JSON, base64, or file path) or fallback file."""
        raw = self.service_account_json
        if raw:
            # 1. Raw JSON string
            if raw.lstrip().startswith("{"):
                try:
                    return json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise SheetsServiceError("GOOGLE_SERVICE_ACCOUNT_JSON contains invalid JSON.") from exc

            # 2. File path
            if os.path.exists(raw):
                try:
                    with open(raw, "r", encoding="utf-8") as fh:
                        return json.load(fh)
                except Exception as exc:
                    raise SheetsServiceError("Failed to read service account JSON file.") from exc

            # 3. Base64-encoded JSON
            try:
                decoded = base64.b64decode(raw).decode("utf-8")
                if decoded.lstrip().startswith("{"):
                    return json.loads(decoded)
            except Exception as exc:
                raise SheetsServiceError(
                    "GOOGLE_SERVICE_ACCOUNT_JSON must be valid JSON, base64 JSON, or an existing file path."
                ) from exc

        # 4. Fallback to legacy creds.json if present locally
        if self.legacy_creds_file and os.path.exists(self.legacy_creds_file):
            try:
                with open(self.legacy_creds_file, "r", encoding="utf-8") as fh:
                    return json.load(fh)
            except Exception as exc:
                raise SheetsServiceError("Failed to read legacy creds.json file.") from exc

        return None

    def is_cms_configured(self) -> bool:
        """Return True if a spreadsheet ID and credentials source are configured."""
        if not self.spreadsheet_id or self.spreadsheet_id == "your-google-spreadsheet-id":
            return False
        has_creds = bool(self.service_account_json) or (
            bool(self.legacy_creds_file) and os.path.exists(self.legacy_creds_file)
        )
        return bool(has_creds)

    def _get_client(self) -> gspread.Client:
        """Build or return authorized gspread client using google-auth."""
        with self._lock:
            if self._client is not None:
                return self._client

            info = self._load_service_account_info()
            if not info:
                raise SheetsServiceError(
                    "Google Service Account credentials are not configured. Set GOOGLE_SERVICE_ACCOUNT_JSON."
                )

            try:
                creds = Credentials.from_service_account_info(info, scopes=SCOPES)
                self._service_account_email = str(info.get("client_email", ""))
                client = gspread.authorize(creds)
                client.set_timeout(self.timeout_seconds)
                self._client = client
                return client
            except (GoogleAuthError, ValueError, KeyError) as exc:
                raise SheetsServiceError(f"Invalid Google Service Account credentials: {exc}") from exc

    def reset_client(self) -> None:
        with self._lock:
            self._client = None
            self._spreadsheets.clear()
            self._worksheet_titles.clear()
            self._last_status_ts = 0.0

    def open_spreadsheet(self, sheet_id: Optional[str] = None, force_refresh: bool = False) -> gspread.Spreadsheet:
        target_id = (sheet_id or self.spreadsheet_id).strip()
        if not target_id:
            raise SheetsServiceError("PROJECTS_SHEET_ID environment variable is not configured.")
        with self._lock:
            if not force_refresh and target_id in self._spreadsheets:
                ts, cached_ss = self._spreadsheets[target_id]
                import time
                if time.time() - ts < 300:
                    return cached_ss
        try:
            client = self._get_client()
            ss = client.open_by_key(target_id)
            with self._lock:
                import time
                self._spreadsheets[target_id] = (time.time(), ss)
            return ss
        except SpreadsheetNotFound as exc:
            raise SheetsServiceError(
                "Spreadsheet not found or not shared with the service account email."
            ) from exc
        except APIError as exc:
            raise SheetsServiceError(f"Google Sheets API error: {exc}") from exc
        except SheetsServiceError:
            raise
        except Exception as exc:
            raise SheetsServiceError(f"Unable to connect to Google Sheets: {exc}") from exc

    def get_primary_sheet(self, sheet_id: str) -> gspread.Worksheet:
        """Open first worksheet of a spreadsheet (used for visitor and contact sheets)."""
        spreadsheet = self.open_spreadsheet(sheet_id)
        return spreadsheet.sheet1

    def get_service_account_email(self) -> str:
        """Return configured service account client_email safely without loading full auth if not needed."""
        if self._service_account_email:
            return self._service_account_email
        try:
            info = self._load_service_account_info()
            if info and info.get("client_email"):
                self._service_account_email = str(info["client_email"])
        except Exception:
            pass
        return self._service_account_email

    def test_connection(self, force_refresh: bool = False) -> Dict[str, Any]:
        """Verify Google Sheets connectivity and return safe status summary."""
        import time

        if not force_refresh and self._last_status_ts and (time.time() - self._last_status_ts < 60):
            return dict(self._last_status)

        checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        sa_email = self.get_service_account_email()
        if not self.spreadsheet_id or self.spreadsheet_id == "your-google-spreadsheet-id":
            status = {
                "connected": False,
                "status": "not_configured",
                "message": "PROJECTS_SHEET_ID is not set. Using safe fallback catalogue.",
                "service_account_email": sa_email,
                "worksheets": [],
                "checked_at": checked_at,
            }
            self._last_status = status
            self._last_status_ts = time.time()
            return status

        try:
            spreadsheet = self.open_spreadsheet(force_refresh=force_refresh)
            worksheets = [ws.title for ws in spreadsheet.worksheets()]
            with self._lock:
                self._worksheet_titles[self.spreadsheet_id] = list(worksheets)
            status = {
                "connected": True,
                "status": "connected",
                "message": f"Connected to Google Sheets ({len(worksheets)} worksheet(s)).",
                "service_account_email": self._service_account_email,
                "worksheets": worksheets,
                "checked_at": checked_at,
            }
            self._last_status = status
            self._last_status_ts = time.time()
            return status
        except SheetsServiceError as exc:
            status = {
                "connected": False,
                "status": "error",
                "message": str(exc),
                "service_account_email": self._service_account_email,
                "worksheets": [],
                "checked_at": checked_at,
            }
            self._last_status = status
            self._last_status_ts = time.time()
            return status

    def get_last_status(self) -> Dict[str, Any]:
        return dict(self._last_status)

    def ensure_worksheet(
        self,
        worksheet_name: str,
        headers: List[str],
        check_headers: bool = True,
    ) -> gspread.Worksheet:
        """Return existing worksheet or create it with headers if missing."""
        with self._lock:
            spreadsheet = self.open_spreadsheet()
            try:
                ws = spreadsheet.worksheet(worksheet_name)
            except WorksheetNotFound:
                ws = spreadsheet.add_worksheet(
                    title=worksheet_name,
                    rows=200,
                    cols=max(len(headers) + 2, 12),
                )
                ws.append_row(headers, value_input_option="RAW")
                # Refresh cached spreadsheet metadata so subsequent lookups know about new tab
                self.open_spreadsheet(force_refresh=True)
                return ws
            except (APIError, GSpreadException) as exc:
                raise SheetsServiceError(f"Failed accessing worksheet '{worksheet_name}': {exc}") from exc

            if not check_headers:
                return ws

            # Ensure header row exists if worksheet is blank
            try:
                existing_first_row = ws.row_values(1)
                if not existing_first_row:
                    ws.append_row(headers, value_input_option="RAW")
                elif existing_first_row != headers and len(existing_first_row) < len(headers):
                    # Extend missing trailing headers without overwriting existing columns
                    end_col = _col_letter(len(headers))
                    ws.update(f"A1:{end_col}1", [headers], value_input_option="RAW")
            except (APIError, GSpreadException) as exc:
                raise SheetsServiceError(f"Failed reading headers for '{worksheet_name}': {exc}") from exc
            return ws

    def get_all_records(
        self,
        worksheet_name: str,
        headers: List[str],
        create_if_missing: bool = False,
    ) -> List[Dict[str, str]]:
        """Read all rows from worksheet into list of dicts keyed by header."""
        with self._lock:
            spreadsheet = self.open_spreadsheet()
            try:
                ws = spreadsheet.worksheet(worksheet_name)
            except WorksheetNotFound:
                if create_if_missing:
                    ws = self.ensure_worksheet(worksheet_name, headers)
                else:
                    return []
            except (APIError, GSpreadException) as exc:
                raise SheetsServiceError(f"Error opening worksheet '{worksheet_name}': {exc}") from exc

            try:
                values = ws.get_all_values()
            except (APIError, GSpreadException) as exc:
                raise SheetsServiceError(f"Error reading worksheet '{worksheet_name}': {exc}") from exc

            if not values:
                return []

            return self._values_to_records(values)

    @staticmethod
    def _values_to_records(values: List[List[str]]) -> List[Dict[str, str]]:
        """Convert 2D sheet values (header row + data rows) into list of dicts."""
        if not values:
            return []
        sheet_headers = [str(h).strip() for h in values[0]]
        records: List[Dict[str, str]] = []
        for row in values[1:]:
            if not any(str(cell).strip() for cell in row):
                continue
            padded = list(row) + [""] * max(0, len(sheet_headers) - len(row))
            record = {sheet_headers[i]: str(padded[i]) for i in range(len(sheet_headers)) if sheet_headers[i]}
            records.append(record)
        return records

    def get_batch_records(self, worksheet_names: List[str]) -> Dict[str, List[Dict[str, str]]]:
        """Read multiple worksheets in ONE Google Sheets API values:batchGet call."""
        unique_names = [name for name in dict.fromkeys(str(n).strip() for n in worksheet_names if str(n).strip())]
        if not unique_names:
            return {}

        with self._lock:
            spreadsheet = self.open_spreadsheet()
            results: Dict[str, List[Dict[str, str]]] = {}

            def _fetch_batch(names_to_fetch: List[str]) -> Dict[str, List[Dict[str, str]]]:
                if not names_to_fetch:
                    return {}
                ranges = [f"'{name}'" for name in names_to_fetch]
                payload = spreadsheet.values_batch_get(ranges=ranges)
                value_ranges = payload.get("valueRanges") or []
                mapped: Dict[str, List[Dict[str, str]]] = {}
                for idx, name in enumerate(names_to_fetch):
                    vals = value_ranges[idx].get("values", []) if idx < len(value_ranges) else []
                    mapped[name] = self._values_to_records(vals)
                return mapped

            try:
                results.update(_fetch_batch(unique_names))
                return results
            except APIError as exc:
                # If a worksheet tab has not been created yet, filter against existing titles cleanly
                try:
                    existing_titles = {ws.title for ws in spreadsheet.worksheets()}
                    self._worksheet_titles[self.spreadsheet_id] = list(existing_titles)
                    present = [name for name in unique_names if name in existing_titles]
                    results.update(_fetch_batch(present))
                    for name in unique_names:
                        if name not in results:
                            results[name] = []
                    return results
                except (APIError, GSpreadException) as inner_exc:
                    raise SheetsServiceError(f"Batch Google Sheets read failed: {inner_exc}") from exc
            except SheetsServiceError:
                raise
            except (GSpreadException, Exception) as exc:
                raise SheetsServiceError(f"Batch Google Sheets read failed: {exc}") from exc

    def append_record(self, worksheet_name: str, headers: List[str], row_values: List[str]) -> None:
        """Append a single validated row to the worksheet."""
        with self._lock:
            ws = self.ensure_worksheet(worksheet_name, headers)
            try:
                ws.append_row(row_values, value_input_option="RAW")
            except (APIError, GSpreadException) as exc:
                raise SheetsServiceError(f"Failed appending row to '{worksheet_name}': {exc}") from exc

    def update_record_by_id(
        self,
        worksheet_name: str,
        headers: List[str],
        id_field: str,
        target_id: str,
        row_values: List[str],
    ) -> bool:
        """Update an existing row matching id_field == target_id. Returns True if found."""
        with self._lock:
            ws = self.ensure_worksheet(worksheet_name, headers)
            try:
                values = ws.get_all_values()
                if not values:
                    return False
                sheet_headers = [h.strip() for h in values[0]]
                if id_field not in sheet_headers:
                    return False
                id_col_idx = sheet_headers.index(id_field)

                for row_num, row in enumerate(values[1:], start=2):
                    cell_val = row[id_col_idx].strip() if id_col_idx < len(row) else ""
                    if cell_val == str(target_id).strip():
                        end_col = _col_letter(len(row_values))
                        ws.update(f"A{row_num}:{end_col}{row_num}", [row_values], value_input_option="RAW")
                        return True
                return False
            except (APIError, GSpreadException) as exc:
                raise SheetsServiceError(f"Failed updating '{worksheet_name}': {exc}") from exc

    def upsert_singleton(
        self,
        worksheet_name: str,
        headers: List[str],
        key_field: str,
        key_value: str,
        row_values: List[str],
    ) -> None:
        """Update row by key_field or append if not present."""
        updated = self.update_record_by_id(worksheet_name, headers, key_field, key_value, row_values)
        if not updated:
            self.append_record(worksheet_name, headers, row_values)

    def replace_all_rows(self, worksheet_name: str, headers: List[str], rows: List[List[str]]) -> None:
        """Replace worksheet contents atomically (used for seeding or reordering)."""
        with self._lock:
            ws = self.ensure_worksheet(worksheet_name, headers, check_headers=False)
            try:
                ws.clear()
                payload = [headers] + rows
                end_col = _col_letter(len(headers))
                ws.update(f"A1:{end_col}{len(payload)}", payload, value_input_option="RAW")
            except (APIError, GSpreadException) as exc:
                raise SheetsServiceError(f"Failed writing rows to '{worksheet_name}': {exc}") from exc

    def delete_record_by_id(
        self,
        worksheet_name: str,
        headers: List[str],
        id_field: str,
        target_id: str,
    ) -> bool:
        """Permanently delete a row matching id_field == target_id. Returns True if deleted."""
        with self._lock:
            ws = self.ensure_worksheet(worksheet_name, headers, check_headers=False)
            try:
                values = ws.get_all_values()
                if not values:
                    return False
                sheet_headers = [h.strip() for h in values[0]]
                if id_field not in sheet_headers:
                    return False
                id_col_idx = sheet_headers.index(id_field)

                for row_num, row in enumerate(values[1:], start=2):
                    cell_val = row[id_col_idx].strip() if id_col_idx < len(row) else ""
                    if cell_val == str(target_id).strip():
                        ws.delete_rows(row_num)
                        return True
                return False
            except (APIError, GSpreadException) as exc:
                raise SheetsServiceError(f"Failed deleting from '{worksheet_name}': {exc}") from exc
