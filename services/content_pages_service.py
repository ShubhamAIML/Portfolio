"""Dashboard-only HTML Content Pages service for shareable hosted HTML pages."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple
import uuid

import requests  # pyrefly: ignore[untyped-import]

from models.schemas import (
    CONTENT_PAGES_HEADERS,
    _extract_google_drive_file_id,
    convert_google_drive_download_url,
    is_safe_url,
    parse_int,
    slugify,
    utc_now_iso,
)
from services.base_cms_service import BaseCollectionService
from services.cache_service import CacheService
from services.default_seed import DEFAULT_CONTENT_PAGES
from services.google_sheets import GoogleSheetsClient


SHEET_HTML_CHAR_LIMIT = 45000
VALID_CONTENT_STATUSES = ("active", "hidden")
_EXTERNAL_HTML_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def infer_content_storage_provider(item: Dict[str, Any]) -> str:
    storage_url = str(item.get("storage_url") or "").strip().lower()
    if "res.cloudinary.com" in storage_url or "cloudinary.com/" in storage_url:
        return "cloudinary"
    if "drive.google.com" in storage_url or "drive.usercontent.google.com" in storage_url or "docs.google.com" in storage_url:
        return "gdrive"
    if storage_url.startswith("local://"):
        return "local"
    if storage_url.startswith(("http://", "https://")):
        return "external"
    if item.get("html_content"):
        return "sheets"
    return "sheets"


def normalize_content_page(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    title = str(data.get("title", "")).strip()
    if not title:
        raise ValueError("Content title is required.")

    raw_slug = str(data.get("slug", "")).strip() or title
    clean_slug = slugify(raw_slug)

    html_content = str(data.get("html_content", "") or "")
    storage_url = str(data.get("storage_url", "") or "").strip()
    if storage_url and not storage_url.startswith("local://"):
        if not is_safe_url(storage_url, allow_relative=False):
            raise ValueError("External HTML URL must be a valid http(s) URL.")
        if "drive.google.com" in storage_url.lower() or "docs.google.com" in storage_url.lower():
            storage_url = convert_google_drive_download_url(storage_url)
    if not html_content and not storage_url and existing:
        html_content = str(existing.get("html_content", "") or "")
        storage_url = str(existing.get("storage_url", "") or "").strip()

    if not html_content and not storage_url:
        raise ValueError("Please upload an HTML file or provide a Google Drive / External HTML link.")

    if len(html_content) > SHEET_HTML_CHAR_LIMIT and not storage_url:
        raise ValueError("HTML content exceeds Google Sheets cell limit without external storage URL.")

    status = str(data.get("status", "active")).strip().lower()
    if status not in VALID_CONTENT_STATUSES:
        status = "active"

    size_bytes = parse_int(data.get("size_bytes", 0), default=0)
    if size_bytes <= 0 and html_content:
        size_bytes = len(html_content.encode("utf-8"))

    created_at = str(data.get("created_at") or (existing or {}).get("created_at") or utc_now_iso()).strip()

    return {
        "id": str(data.get("id", "")).strip(),
        "title": title,
        "slug": clean_slug,
        "filename": str(data.get("filename", "") or (existing or {}).get("filename") or f"{clean_slug}.html").strip(),
        "html_content": html_content,
        "storage_url": storage_url,
        "size_bytes": size_bytes,
        "status": status,
        "created_at": created_at,
        "updated_at": utc_now_iso(),
    }


def serialize_content_page_row(item: Dict[str, Any]) -> List[str]:
    return [
        str(item.get("id", "")),
        str(item.get("title", "")),
        str(item.get("slug", "")),
        str(item.get("filename", "")),
        str(item.get("html_content", "")),
        str(item.get("storage_url", "")),
        str(item.get("size_bytes", 0)),
        str(item.get("status", "active")),
        str(item.get("created_at", "")),
        str(item.get("updated_at", "")),
    ]


def deserialize_content_page_row(row: Dict[str, str]) -> Dict[str, Any]:
    status = str(row.get("status", "active")).strip().lower()
    if status not in VALID_CONTENT_STATUSES:
        status = "active"
    return {
        "id": str(row.get("id", "")).strip(),
        "title": str(row.get("title", "")).strip(),
        "slug": slugify(str(row.get("slug", "") or row.get("title", ""))),
        "filename": str(row.get("filename", "")).strip() or "page.html",
        "html_content": str(row.get("html_content", "") or ""),
        "storage_url": str(row.get("storage_url", "")).strip(),
        "size_bytes": parse_int(row.get("size_bytes", 0), default=0),
        "status": status,
        "created_at": str(row.get("created_at", "")).strip(),
        "updated_at": str(row.get("updated_at", "")).strip(),
    }


class ContentPagesService(BaseCollectionService):
    """Stores dashboard-uploaded HTML files and resolves shareable links without listing them on public portfolio."""

    def __init__(self, sheets_client: GoogleSheetsClient, cache: CacheService, local_dir: str):
        super().__init__(
            sheets_client=sheets_client,
            cache=cache,
            worksheet_name="ContentPages",
            headers=CONTENT_PAGES_HEADERS,
            cache_key="cms:content_pages",
            default_items=DEFAULT_CONTENT_PAGES,
            deserializer=deserialize_content_page_row,
            serializer=serialize_content_page_row,
            normalizer=normalize_content_page,
            id_prefix="cnt",
            public_statuses=("active",),
        )
        self.local_dir = local_dir

    def _sort_items(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return sorted(
            items,
            key=lambda x: str(x.get("updated_at") or x.get("created_at") or ""),
            reverse=True,
        )

    def list_admin_summary(self, force_refresh: bool = False) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Return lightweight metadata (without inline HTML body) for dashboard listing."""
        items, warning = self.list_all(force_refresh=force_refresh)
        summary = [
            {
                "id": item.get("id", ""),
                "title": item.get("title", ""),
                "slug": item.get("slug", ""),
                "filename": item.get("filename", ""),
                "storage_url": item.get("storage_url", ""),
                "storage_provider": infer_content_storage_provider(item),
                "size_bytes": item.get("size_bytes", 0),
                "status": item.get("status", "active"),
                "created_at": item.get("created_at", ""),
                "updated_at": item.get("updated_at", ""),
            }
            for item in items
        ]
        summary.sort(key=lambda x: x.get("updated_at") or x.get("created_at") or "", reverse=True)
        return summary, warning

    def ensure_unique_slug(self, base_slug: str, exclude_id: str = "") -> str:
        items, _ = self.list_all()
        existing_slugs = {
            str(it.get("slug", ""))
            for it in items
            if str(it.get("id", "")) != exclude_id
        }
        candidate = slugify(base_slug)
        if candidate not in existing_slugs:
            return candidate
        idx = 2
        while f"{candidate}-{idx}" in existing_slugs:
            idx += 1
        return f"{candidate}-{idx}"

    def create_from_upload(
        self,
        title: str,
        raw_bytes: bytes,
        filename: str,
        slug: str = "",
        image_service: Any = None,
        storage_mode: str = "auto",
    ) -> Dict[str, Any]:
        if not raw_bytes:
            raise ValueError("Uploaded HTML file is empty.")
        try:
            html_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            html_text = raw_bytes.decode("latin-1", errors="replace")

        clean_title = (title or "").strip() or os.path.splitext(filename or "Shared Page")[0].replace("-", " ").replace("_", " ").strip()
        unique_slug = self.ensure_unique_slug(slug or clean_title)
        mode = (storage_mode or "auto").strip().lower()
        if mode not in {"auto", "cloudinary"}:
            mode = "auto"

        has_cloud = bool(image_service and getattr(image_service, "has_external_storage", False))
        if mode == "cloudinary" and not has_cloud:
            raise ValueError("Cloudinary is not configured in .env. Add CLOUDINARY_* credentials or use Auto / Google Drive link.")

        inline_html = ""
        storage_url = ""
        if mode == "cloudinary":
            storage_url = image_service.upload_raw_bytes(
                raw_bytes,
                filename=f"{unique_slug}.html",
                mimetype="text/html; charset=utf-8",
            )
            # Keep compact inline HTML backup in Sheets (<=45KB) so /content/<slug> always loads even if Cloudinary blocks raw HTML delivery
            if len(html_text) <= SHEET_HTML_CHAR_LIMIT:
                inline_html = html_text
        elif len(html_text) <= SHEET_HTML_CHAR_LIMIT:
            inline_html = html_text
            if has_cloud:
                try:
                    storage_url = image_service.upload_raw_bytes(
                        raw_bytes,
                        filename=f"{unique_slug}.html",
                        mimetype="text/html; charset=utf-8",
                    )
                except Exception:
                    storage_url = ""
        elif has_cloud:
            storage_url = image_service.upload_raw_bytes(
                raw_bytes,
                filename=f"{unique_slug}.html",
                mimetype="text/html; charset=utf-8",
            )
        else:
            os.makedirs(self.local_dir, exist_ok=True)
            safe_name = f"{uuid.uuid4().hex[:8]}_{unique_slug}.html"
            dest = os.path.join(self.local_dir, safe_name)
            with open(dest, "wb") as fh:
                fh.write(raw_bytes)
            storage_url = f"local://{safe_name}"

        return self.create(
            {
                "title": clean_title,
                "slug": unique_slug,
                "filename": filename or f"{unique_slug}.html",
                "html_content": inline_html,
                "storage_url": storage_url,
                "size_bytes": len(raw_bytes),
                "status": "active",
            }
        )

    def create_from_external_url(
        self,
        title: str,
        external_url: str,
        slug: str = "",
    ) -> Dict[str, Any]:
        """Create a shareable /content/<slug> page backed by Google Drive, Cloudinary, or external HTTPS HTML URL."""
        cleaned_url = (external_url or "").strip()
        if not cleaned_url or not is_safe_url(cleaned_url, allow_relative=False):
            raise ValueError("Please enter a valid https:// link (Google Drive, Cloudinary, or hosted HTML URL).")

        lower_url = cleaned_url.lower()
        if "drive.google.com" in lower_url or "docs.google.com" in lower_url:
            file_id = _extract_google_drive_file_id(cleaned_url)
            if not file_id:
                raise ValueError("Could not detect Google Drive File ID. Use a link like drive.google.com/file/d/<ID>/view.")
            cleaned_url = convert_google_drive_download_url(cleaned_url)
            default_filename = f"drive_{file_id[:10]}.html"
        else:
            tail = cleaned_url.split("?")[0].rstrip("/").rsplit("/", 1)[-1] or "page.html"
            default_filename = tail if "." in tail else f"{tail}.html"

        clean_title = (title or "").strip()
        if not clean_title:
            raise ValueError("Page title is required.")
        unique_slug = self.ensure_unique_slug(slug or clean_title)

        return self.create(
            {
                "title": clean_title,
                "slug": unique_slug,
                "filename": default_filename,
                "html_content": "",
                "storage_url": cleaned_url,
                "size_bytes": 0,
                "status": "active",
            }
        )

    def resolve_public_html(self, slug: str) -> Optional[Tuple[Dict[str, Any], str]]:
        """Return (item, html_text) for an active shareable HTML page slug, or None."""
        clean_slug = slugify(slug)
        items = self.list_public()
        match = next((it for it in items if it.get("slug") == clean_slug), None)
        if not match:
            return None

        inline_html = match.get("html_content") or ""
        if inline_html:
            return match, inline_html

        storage_url = str(match.get("storage_url") or "").strip()
        if storage_url.startswith("local://"):
            fname = storage_url[len("local://"):].replace("..", "").strip("/\\")
            path = os.path.join(self.local_dir, fname)
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    return match, fh.read()
            return None

        if storage_url and is_safe_url(storage_url, allow_relative=False):
            cache_key = f"content_html:{clean_slug}"
            cached_body = self.cache.get(cache_key)
            if isinstance(cached_body, str) and cached_body:
                return match, cached_body

            fetch_url = storage_url
            is_drive = "drive.google.com" in storage_url.lower() or "docs.google.com" in storage_url.lower()
            if is_drive:
                fetch_url = convert_google_drive_download_url(storage_url)

            try:
                resp = requests.get(fetch_url, headers=_EXTERNAL_HTML_HEADERS, timeout=12, allow_redirects=True)
                if is_drive and resp.url and "accounts.google.com" in resp.url.lower():
                    return None
                if is_drive and resp.ok and "drive.google.com" in (resp.url or "").lower() and "confirm=" in (resp.text or ""):
                    file_id = _extract_google_drive_file_id(storage_url)
                    if file_id:
                        resp = requests.get(
                            f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t",
                            headers=_EXTERNAL_HTML_HEADERS,
                            timeout=12,
                            allow_redirects=True,
                        )
                if resp.ok and resp.text:
                    self.cache.set(cache_key, resp.text)
                    return match, resp.text
            except requests.RequestException:
                return None
        return None
