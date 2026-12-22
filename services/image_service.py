"""Image & document validation and upload handling (supports Cloudinary + local dev fallback)."""

from __future__ import annotations

import hashlib
import logging
import os
import time
from typing import Any, Dict, List, Tuple
import uuid

import requests  # pyrefly: ignore[untyped-import]
from werkzeug.utils import secure_filename

from models.schemas import is_safe_url, normalize_image_url

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif", "svg"}
ALLOWED_DOCUMENT_EXTENSIONS = {"pdf"}
ALLOWED_VIDEO_EXTENSIONS = {"mp4", "webm", "mov"}
ALLOWED_MEDIA_DOC_EXTENSIONS = {"pdf", "doc", "docx", "txt", "csv", "zip", "md", "json", "html", "htm"}


class ImageService:
    """Validates image URLs and handles optional file uploads."""

    def __init__(
        self,
        local_upload_folder: str,
        cloudinary_cloud_name: str = "",
        cloudinary_api_key: str = "",
        cloudinary_api_secret: str = "",
        max_bytes: int = 5 * 1024 * 1024,
    ):
        self.local_upload_folder = local_upload_folder
        self.cloud_name = (cloudinary_cloud_name or "").strip()
        self.api_key = (cloudinary_api_key or "").strip()
        self.api_secret = (cloudinary_api_secret or "").strip()
        self.max_bytes = max_bytes

    @property
    def has_external_storage(self) -> bool:
        return bool(self.cloud_name and self.api_key and self.api_secret)

    @staticmethod
    def allowed_filename(filename: str, allowed_extensions: set[str] | None = None) -> bool:
        if not filename or "." not in filename:
            return False
        ext = filename.rsplit(".", 1)[1].lower()
        return ext in (allowed_extensions or ALLOWED_IMAGE_EXTENSIONS)

    @staticmethod
    def validate_image_url(url: str) -> Tuple[bool, str]:
        cleaned = normalize_image_url(url)
        if not cleaned:
            return False, "Image URL cannot be empty."
        if not is_safe_url(cleaned, allow_relative=True):
            return False, "Image URL must be an http(s) URL or a /static/ path."
        return True, cleaned

    def save_uploaded_image(self, file_storage) -> Dict[str, Any]:
        """Validate and upload image to Cloudinary (if configured) or local static/uploads."""
        return self._save_uploaded_asset(
            file_storage=file_storage,
            allowed_extensions=ALLOWED_IMAGE_EXTENSIONS,
            empty_msg="No image file was provided.",
            kind_label="image",
            folder="shubcodex_portfolio",
            resource_type="image",
        )

    def save_uploaded_file(self, file_storage) -> Dict[str, Any]:
        """Validate and upload PDF resume/document to Cloudinary (if configured) or local static/uploads."""
        return self._save_uploaded_asset(
            file_storage=file_storage,
            allowed_extensions=ALLOWED_DOCUMENT_EXTENSIONS,
            empty_msg="No PDF file was provided.",
            kind_label="document",
            folder="shubcodex_portfolio/files",
            resource_type="raw",
        )

    def save_uploaded_video(self, file_storage) -> Dict[str, Any]:
        """Validate and upload short reel video to Cloudinary (if configured) or local static/uploads."""
        return self._save_uploaded_asset(
            file_storage=file_storage,
            allowed_extensions=ALLOWED_VIDEO_EXTENSIONS,
            empty_msg="No video file was provided.",
            kind_label="video",
            folder="shubcodex_portfolio/reels",
            resource_type="video",
        )

    def upload_raw_bytes(self, data: bytes, filename: str, mimetype: str = "text/html", folder: str = "shubcodex_portfolio/html") -> str:
        """Upload raw bytes (e.g., large HTML content pages) to Cloudinary if configured."""
        if not self.has_external_storage:
            raise ValueError("Cloudinary is not configured.")
        safe_name = secure_filename(filename or "page.html") or "page.html"
        return self._upload_to_cloudinary(
            data=data,
            filename=safe_name,
            mimetype=mimetype,
            folder=folder,
            resource_type="raw",
        )

    def _save_uploaded_asset(
        self,
        file_storage,
        allowed_extensions: set[str],
        empty_msg: str,
        kind_label: str,
        folder: str,
        resource_type: str,
    ) -> Dict[str, Any]:
        if not file_storage or not file_storage.filename:
            raise ValueError(empty_msg)
        if not self.allowed_filename(file_storage.filename, allowed_extensions):
            raise ValueError(
                f"Unsupported {kind_label} format. Allowed: {', '.join(sorted(allowed_extensions))}."
            )

        data = file_storage.read()
        if not data:
            raise ValueError("Uploaded file is empty.")
        if len(data) > self.max_bytes:
            raise ValueError(f"File exceeds maximum size of {self.max_bytes // (1024 * 1024)} MB.")

        safe_name = secure_filename(file_storage.filename)
        if self.has_external_storage:
            url = self._upload_to_cloudinary(
                data,
                safe_name,
                file_storage.mimetype or "application/octet-stream",
                folder=folder,
                resource_type=resource_type,
            )
            return {
                "url": url,
                "storage": "cloudinary",
                "warning": "",
            }

        os.makedirs(self.local_upload_folder, exist_ok=True)
        unique_name = f"{uuid.uuid4().hex[:10]}_{safe_name}"
        dest = os.path.join(self.local_upload_folder, unique_name)
        with open(dest, "wb") as fh:
            fh.write(data)

        return {
            "url": f"/static/uploads/{unique_name}",
            "storage": "local",
            "warning": (
                "Saved to local static/uploads/. Configure CLOUDINARY_* env vars in .env for persistent cloud hosting."
            ),
        }

    def test_cloudinary_connection(self) -> Tuple[bool, str]:
        """Verify configured Cloudinary API credentials against the Admin ping/resources API."""
        if not self.has_external_storage:
            return (
                False,
                "Cloudinary is not configured. Set CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET in .env.",
            )
        endpoint = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/resources/image"
        try:
            resp = requests.get(
                endpoint,
                params={"max_results": 1},
                auth=(self.api_key, self.api_secret),
                timeout=10,
            )
            if resp.ok:
                return True, f"Cloudinary connected ({self.cloud_name})! Auto WebP/AVIF & CDN optimization active."
            err_msg = ""
            try:
                err_msg = str((resp.json() or {}).get("error", {}).get("message", "")).strip()
            except Exception:
                pass
            detail = f": {err_msg}" if err_msg else ""
            return False, f"Cloudinary authentication failed ({resp.status_code}){detail}"
        except requests.RequestException as exc:
            return False, f"Unable to reach Cloudinary API: {exc}"

    def _cloudinary_display_url(self, url: str, resource_type: str, fmt: str = "") -> str:
        clean_url = (url or "").strip()
        if not clean_url:
            return ""
        fmt_lower = (fmt or "").strip().lower()
        if (
            resource_type == "image"
            and fmt_lower not in {"svg", "pdf"}
            and not clean_url.lower().endswith(".svg")
            and not clean_url.lower().endswith(".pdf")
            and "/image/upload/" in clean_url
            and "/image/upload/f_auto" not in clean_url
        ):
            clean_url = clean_url.replace("/image/upload/", "/image/upload/f_auto,q_auto/", 1)
        return clean_url

    @staticmethod
    def _is_document_asset(resource_type: str, fmt: str, public_id: str, url: str) -> bool:
        if resource_type == "raw":
            return True
        if (fmt or "").strip().lower() in ALLOWED_MEDIA_DOC_EXTENSIONS:
            return True
        combined = f"{public_id} {url}".lower()
        return any(combined.endswith(f".{ext}") or f".{ext}?" in combined for ext in ALLOWED_MEDIA_DOC_EXTENSIONS)

    def list_cloudinary_assets(
        self,
        resource_type: str = "all",
        max_results: int = 100,
        image_cursor: str = "",
        raw_cursor: str = "",
    ) -> Dict[str, Any]:
        """Fetch uploaded images, PDFs, and documents from Cloudinary Admin API with cursor pagination."""
        if not self.has_external_storage:
            raise ValueError(
                "Cloudinary is not configured. Set CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET in .env."
            )
        rtype = (resource_type or "all").strip().lower()
        if rtype not in {"all", "image", "raw"}:
            raise ValueError("Invalid resource_type. Expected 'all', 'image', or 'raw'.")

        img_cur = (image_cursor or "").strip()
        raw_cur = (raw_cursor or "").strip()
        cursor_map = {"image": img_cur, "raw": raw_cur}

        if rtype == "all":
            if img_cur or raw_cur:
                types_to_fetch = [t for t in ("image", "raw") if cursor_map.get(t)]
            else:
                types_to_fetch = ["image", "raw"]
        else:
            types_to_fetch = [rtype]

        limit = min(max(max_results or 100, 1), 500)
        assets: List[Dict[str, Any]] = []
        next_cursors: Dict[str, str] = {"image": "", "raw": ""}

        for current_type in types_to_fetch:
            endpoint = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/resources/{current_type}"
            req_params: Dict[str, Any] = {"type": "upload", "max_results": limit}
            if cursor_map.get(current_type):
                req_params["next_cursor"] = cursor_map[current_type]
            try:
                resp = requests.get(
                    endpoint,
                    params=req_params,
                    auth=(self.api_key, self.api_secret),
                    timeout=15,
                )
            except requests.RequestException as exc:
                raise RuntimeError(f"Unable to reach Cloudinary API: {exc}") from exc

            if not resp.ok:
                err_msg = ""
                try:
                    err_msg = str((resp.json() or {}).get("error", {}).get("message", "")).strip()
                except Exception:
                    pass
                detail = f": {err_msg}" if err_msg else ""
                raise RuntimeError(f"Cloudinary list failed ({resp.status_code}){detail}")

            payload = resp.json() or {}
            next_cursors[current_type] = str(payload.get("next_cursor") or "").strip()
            for item in payload.get("resources") or []:
                public_id = str(item.get("public_id") or "").strip()
                if not public_id:
                    continue
                res_type = str(item.get("resource_type") or current_type).strip().lower()
                raw_url = str(item.get("secure_url") or item.get("url") or "").strip()
                fmt = str(item.get("format") or "").strip().lower()
                if not fmt and "." in public_id.rsplit("/", 1)[-1]:
                    fmt = public_id.rsplit(".", 1)[-1].lower()
                if not fmt and "." in raw_url.split("?", 1)[0].rsplit("/", 1)[-1]:
                    fmt = raw_url.split("?", 1)[0].rsplit("/", 1)[-1].rsplit(".", 1)[-1].lower()
                is_doc = self._is_document_asset(res_type, fmt, public_id, raw_url)
                kind = "document" if is_doc else "image"
                base_name = public_id.rsplit("/", 1)[-1]
                filename = base_name if ("." in base_name or not fmt) else f"{base_name}.{fmt}"
                folder = str(
                    item.get("asset_folder")
                    or item.get("folder")
                    or (public_id.rsplit("/", 1)[0] if "/" in public_id else "")
                ).strip()
                display_url = self._cloudinary_display_url(raw_url, res_type, fmt=fmt)

                assets.append(
                    {
                        "public_id": public_id,
                        "asset_id": str(item.get("asset_id") or "").strip(),
                        "resource_type": res_type,
                        "kind": kind,
                        "format": fmt or ("raw" if res_type == "raw" else ""),
                        "filename": filename,
                        "folder": folder,
                        "bytes": int(item.get("bytes") or 0),
                        "width": int(item.get("width") or 0),
                        "height": int(item.get("height") or 0),
                        "created_at": str(item.get("created_at") or "").strip(),
                        "secure_url": raw_url,
                        "url": display_url or raw_url,
                    }
                )

        assets.sort(key=lambda a: a.get("created_at") or "", reverse=True)
        images_count = sum(1 for a in assets if a["kind"] == "image")
        docs_count = sum(1 for a in assets if a["kind"] == "document")
        total_bytes = sum(int(a.get("bytes") or 0) for a in assets)

        return {
            "cloud_name": self.cloud_name,
            "assets": assets,
            "next_cursors": next_cursors,
            "has_more": bool(next_cursors["image"] or next_cursors["raw"]),
            "stats": {
                "total": len(assets),
                "images": images_count,
                "documents": docs_count,
                "total_bytes": total_bytes,
            },
        }

    def delete_cloudinary_asset(self, public_id: str, resource_type: str = "image") -> Dict[str, Any]:
        """Permanently delete an image, PDF, or raw document from Cloudinary and purge CDN cache."""
        if not self.has_external_storage:
            raise ValueError("Cloudinary is not configured.")
        pid = (public_id or "").strip()
        if not pid:
            raise ValueError("public_id is required to delete a Cloudinary asset.")
        rtype = (resource_type or "image").strip().lower()
        if rtype not in {"image", "raw", "video"}:
            raise ValueError("Invalid resource_type for Cloudinary deletion.")

        timestamp = str(int(time.time()))
        to_sign = f"invalidate=true&public_id={pid}&timestamp={timestamp}{self.api_secret}"
        signature = hashlib.sha1(to_sign.encode("utf-8")).hexdigest()

        endpoint = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/{rtype}/destroy"
        try:
            resp = requests.post(
                endpoint,
                data={
                    "api_key": self.api_key,
                    "public_id": pid,
                    "timestamp": timestamp,
                    "invalidate": "true",
                    "signature": signature,
                },
                timeout=20,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"Unable to reach Cloudinary API: {exc}") from exc

        if not resp.ok:
            err_msg = ""
            try:
                err_msg = str((resp.json() or {}).get("error", {}).get("message", "")).strip()
            except Exception:
                pass
            detail = f": {err_msg}" if err_msg else ""
            raise RuntimeError(f"Cloudinary delete failed ({resp.status_code}){detail}")

        payload = resp.json() or {}
        result_status = str(payload.get("result") or "").strip().lower()
        if result_status == "not found":
            raise ValueError(f"Asset '{pid}' was not found on Cloudinary (already deleted or wrong type).")
        if result_status not in {"ok", "deleted"}:
            raise RuntimeError(f"Unexpected Cloudinary delete response: {payload}")

        return {"deleted": pid, "resource_type": rtype, "result": result_status}

    def upload_media_library_asset(self, file_storage) -> Dict[str, Any]:
        """Upload a photo, PDF, or document directly to Cloudinary Media Library."""
        if not self.has_external_storage:
            raise ValueError("Cloudinary is not configured.")
        if not file_storage or not file_storage.filename:
            raise ValueError("No file was provided.")

        ext = file_storage.filename.rsplit(".", 1)[1].lower() if "." in file_storage.filename else ""
        if ext in ALLOWED_IMAGE_EXTENSIONS:
            res = self.save_uploaded_image(file_storage)
            res["kind"] = "image"
            res["resource_type"] = "image"
            return res
        if ext in ALLOWED_MEDIA_DOC_EXTENSIONS:
            res = self._save_uploaded_asset(
                file_storage=file_storage,
                allowed_extensions=ALLOWED_MEDIA_DOC_EXTENSIONS,
                empty_msg="No document file was provided.",
                kind_label="document",
                folder="shubcodex_portfolio/files",
                resource_type="raw",
            )
            res["kind"] = "document"
            res["resource_type"] = "raw"
            return res

        allowed = sorted(ALLOWED_IMAGE_EXTENSIONS | ALLOWED_MEDIA_DOC_EXTENSIONS)
        raise ValueError(f"Unsupported file format. Allowed: {', '.join(allowed)}.")

    def replace_cloudinary_asset(self, file_storage, public_id: str, resource_type: str = "image") -> Dict[str, Any]:
        """Overwrite an existing Cloudinary photo, PDF, or document in-place keeping its public_id."""
        if not self.has_external_storage:
            raise ValueError("Cloudinary is not configured.")
        pid = (public_id or "").strip()
        if not pid:
            raise ValueError("public_id is required to replace a Cloudinary asset.")
        rtype = (resource_type or "image").strip().lower()
        if rtype not in {"image", "raw"}:
            raise ValueError("Invalid resource_type for replacement.")
        if not file_storage or not file_storage.filename:
            raise ValueError("No replacement file was provided.")

        is_pdf_pid = pid.lower().endswith(".pdf")
        allowed_exts = (ALLOWED_MEDIA_DOC_EXTENSIONS if (rtype == "raw" or is_pdf_pid) else ALLOWED_IMAGE_EXTENSIONS)
        if not self.allowed_filename(file_storage.filename, allowed_exts):
            raise ValueError(
                f"Replacement file format must be one of: {', '.join(sorted(allowed_exts))}."
            )

        data = file_storage.read()
        if not data:
            raise ValueError("Replacement file is empty.")
        if len(data) > self.max_bytes:
            raise ValueError(f"File exceeds maximum size of {self.max_bytes // (1024 * 1024)} MB.")

        safe_name = secure_filename(file_storage.filename)
        timestamp = str(int(time.time()))
        to_sign = f"invalidate=true&overwrite=true&public_id={pid}&timestamp={timestamp}{self.api_secret}"
        signature = hashlib.sha1(to_sign.encode("utf-8")).hexdigest()

        endpoint = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/{rtype}/upload"
        resp = requests.post(
            endpoint,
            data={
                "api_key": self.api_key,
                "invalidate": "true",
                "overwrite": "true",
                "public_id": pid,
                "timestamp": timestamp,
                "signature": signature,
            },
            files={"file": (safe_name, data, file_storage.mimetype or "application/octet-stream")},
            timeout=25,
        )
        if not resp.ok:
            err_msg = ""
            try:
                err_msg = str((resp.json() or {}).get("error", {}).get("message", "")).strip()
            except Exception:
                pass
            detail = f": {err_msg}" if err_msg else ""
            raise RuntimeError(f"Cloudinary replace failed ({resp.status_code}){detail}")

        payload = resp.json() or {}
        raw_url = str(payload.get("secure_url") or payload.get("url") or "").strip()
        if not raw_url:
            raise RuntimeError("Cloudinary replace response did not include a file URL.")
        fmt = str(payload.get("format") or "").strip().lower()
        return {
            "public_id": str(payload.get("public_id") or pid),
            "resource_type": rtype,
            "format": fmt,
            "bytes": int(payload.get("bytes") or len(data)),
            "width": int(payload.get("width") or 0),
            "height": int(payload.get("height") or 0),
            "secure_url": raw_url,
            "url": self._cloudinary_display_url(raw_url, rtype, fmt=fmt) or raw_url,
        }

    def _upload_to_cloudinary(
        self,
        data: bytes,
        filename: str,
        mimetype: str,
        folder: str = "shubcodex_portfolio",
        resource_type: str = "image",
    ) -> str:
        timestamp = str(int(time.time()))
        to_sign = f"folder={folder}&timestamp={timestamp}{self.api_secret}"
        signature = hashlib.sha1(to_sign.encode("utf-8")).hexdigest()

        endpoint = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/{resource_type}/upload"
        resp = requests.post(
            endpoint,
            data={
                "api_key": self.api_key,
                "timestamp": timestamp,
                "folder": folder,
                "signature": signature,
            },
            files={"file": (filename, data, mimetype)},
            timeout=25,
        )
        if not resp.ok:
            err_msg = ""
            try:
                err_msg = str((resp.json() or {}).get("error", {}).get("message", "")).strip()
            except Exception:
                pass
            detail = f": {err_msg}" if err_msg else ""
            raise RuntimeError(f"Cloudinary upload failed ({resp.status_code}){detail}")
        payload = resp.json()
        url = str(payload.get("secure_url") or payload.get("url") or "")
        if not url:
            raise RuntimeError("Cloudinary response did not include a file URL.")
        fmt = str(payload.get("format") or "").strip().lower()
        return self._cloudinary_display_url(url, resource_type, fmt=fmt) or url
