"""Dashboard-only HTML Content Pages service for shareable hosted HTML pages."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple
import uuid

import requests  # pyrefly: ignore[untyped-import]

from models.schemas import (
    CONTENT_PAGES_HEADERS,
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


def normalize_content_page(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    title = str(data.get("title", "")).strip()
    if not title:
        raise ValueError("Content title is required.")

    raw_slug = str(data.get("slug", "")).strip() or title
    clean_slug = slugify(raw_slug)

    html_content = str(data.get("html_content", "") or "")
    storage_url = str(data.get("storage_url", "") or "").strip()
    if not html_content and not storage_url and existing:
        html_content = str(existing.get("html_content", "") or "")
        storage_url = str(existing.get("storage_url", "") or "").strip()

    if not html_content and not storage_url:
        raise ValueError("Please upload an HTML file or paste HTML content.")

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
    ) -> Dict[str, Any]:
        if not raw_bytes:
            raise ValueError("Uploaded HTML file is empty.")
        try:
            html_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            html_text = raw_bytes.decode("latin-1", errors="replace")

        clean_title = (title or "").strip() or os.path.splitext(filename or "Shared Page")[0].replace("-", " ").replace("_", " ").strip()
        unique_slug = self.ensure_unique_slug(slug or clean_title)

        inline_html = ""
        storage_url = ""
        if len(html_text) <= SHEET_HTML_CHAR_LIMIT:
            inline_html = html_text
        elif image_service and getattr(image_service, "has_external_storage", False):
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
            try:
                resp = requests.get(storage_url, timeout=10)
                if resp.ok and resp.text:
                    self.cache.set(cache_key, resp.text)
                    return match, resp.text
            except requests.RequestException:
                return None
        return None
