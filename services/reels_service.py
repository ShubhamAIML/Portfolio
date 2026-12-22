"""AI Educational Reels CMS service & safe Instagram metadata/thumbnail resolver."""

from __future__ import annotations

import html
import os
import re
from typing import Any, Dict, List, Optional

import requests  # pyrefly: ignore[untyped-import]

from models.schemas import (
    REELS_HEADERS,
    VALID_ITEM_STATUSES,
    normalize_image_url,
    normalize_url,
    parse_bool,
    parse_instagram_reel,
    parse_int,
    utc_now_iso,
)
from services.base_cms_service import BaseCollectionService
from services.cache_service import CacheService
from services.default_seed import DEFAULT_REELS
from services.google_sheets import GoogleSheetsClient


_IG_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def _unescape_extracted_url(raw: str) -> str:
    cleaned = html.unescape((raw or "").strip())
    cleaned = cleaned.replace("\\u0026", "&").replace("\\/", "/")
    return cleaned.strip()


def _extract_meta_content(page_html: str, prop: str) -> str:
    patterns = [
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]+content=["\']([^"\']+)["\']',
        rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{re.escape(prop)}["\']',
    ]
    for pat in patterns:
        match = re.search(pat, page_html, flags=re.IGNORECASE)
        if match:
            return _unescape_extracted_url(match.group(1))
    return ""


def _resolve_instagram_share_url(raw_url: str, timeout: int = 6) -> str:
    """Resolve mobile instagram.com/share/... links to canonical /reel/<CODE>/ URLs."""
    cleaned = (raw_url or "").strip()
    if "/share/" not in cleaned.lower():
        return cleaned
    try:
        resp = requests.get(cleaned, headers=_IG_HEADERS, timeout=timeout, allow_redirects=True)
        if resp.url and ("instagram.com/reel/" in resp.url or "instagram.com/p/" in resp.url or "instagram.com/reels/" in resp.url):
            return resp.url
        canon = _extract_meta_content(resp.text or "", "og:url")
        if canon and "instagram.com/" in canon:
            return canon
    except requests.RequestException:
        pass
    return cleaned


def _is_valid_media_thumb(url: str) -> bool:
    u = (url or "").strip().lower()
    return u.startswith(("http://", "https://")) and "static.cdninstagram.com/rsrc.php" not in u


def fetch_instagram_reel_metadata(reel_url: str, timeout: int = 6) -> Dict[str, Any]:
    """Resolve canonical Instagram URL, embed URL, and any publicly exposed thumbnail/video metadata."""
    resolved_input = _resolve_instagram_share_url(reel_url, timeout=timeout)
    parsed = parse_instagram_reel(resolved_input)
    if not parsed:
        raise ValueError("Please enter a valid Instagram Reel or Post URL (instagram.com/reel/... or instagram.com/share/...).")

    result: Dict[str, Any] = {
        "shortcode": parsed["shortcode"],
        "instagram_url": parsed["canonical_url"],
        "embed_url": parsed["embed_url"],
        "thumbnail_url": "",
        "video_url": "",
        "title": "",
        "caption": "",
        "warning": "",
    }

    oembed_token = (os.environ.get("INSTAGRAM_OEMBED_TOKEN") or os.environ.get("FACEBOOK_APP_TOKEN") or "").strip()
    if oembed_token:
        try:
            oe = requests.get(
                "https://graph.facebook.com/v20.0/instagram_oembed",
                params={"url": parsed["canonical_url"], "access_token": oembed_token},
                timeout=timeout,
            )
            if oe.ok:
                oe_json = oe.json() or {}
                if _is_valid_media_thumb(str(oe_json.get("thumbnail_url") or "")):
                    result["thumbnail_url"] = str(oe_json["thumbnail_url"]).strip()
                if oe_json.get("title"):
                    result["caption"] = str(oe_json["title"]).strip()[:240]
        except requests.RequestException:
            pass

    for candidate in (parsed["embed_captioned_url"], parsed["embed_url"], parsed["canonical_url"]):
        try:
            resp = requests.get(candidate, headers=_IG_HEADERS, timeout=timeout, allow_redirects=True)
            if not resp.ok or not resp.text:
                continue
            body = resp.text

            if not result["thumbnail_url"]:
                og_img = _extract_meta_content(body, "og:image") or _extract_meta_content(body, "twitter:image")
                if not og_img:
                    img_match = re.search(
                        r'class=["\'][^"\']*EmbeddedMediaImage[^"\']*["\'][^>]+src=["\']([^"\']+)["\']',
                        body,
                        flags=re.IGNORECASE,
                    )
                    if not img_match:
                        img_match = re.search(
                            r'"display_url"\s*:\s*"(https?:[^"\\]*(?:\\.[^"\\]*)*)"',
                            body,
                        )
                    if img_match:
                        og_img = _unescape_extracted_url(img_match.group(1))
                if _is_valid_media_thumb(og_img):
                    result["thumbnail_url"] = og_img

            if not result["video_url"]:
                og_vid = _extract_meta_content(body, "og:video:secure_url") or _extract_meta_content(body, "og:video")
                if not og_vid:
                    vid_match = re.search(
                        r'"video_url"\s*:\s*"(https?:[^"\\]*(?:\\.[^"\\]*)*)"',
                        body,
                    )
                    if not vid_match:
                        vid_match = re.search(
                            r'<video[^>]+src=["\'](https?://[^"\']+)["\']',
                            body,
                            flags=re.IGNORECASE,
                        )
                    if vid_match:
                        og_vid = _unescape_extracted_url(vid_match.group(1))
                if og_vid and og_vid.startswith(("http://", "https://")):
                    result["video_url"] = og_vid

            if not result["caption"]:
                og_title = _extract_meta_content(body, "og:title")
                cap_match = re.search(r'<div class=["\']Caption["\'][^>]*>(.*?)</div>', body, flags=re.DOTALL | re.IGNORECASE)
                raw_cap = re.sub(r"<[^>]+>", " ", cap_match.group(1)) if cap_match else ""
                raw_cap = re.sub(r"\s+", " ", html.unescape(raw_cap)).strip()
                if raw_cap:
                    result["caption"] = raw_cap[:240]
                elif og_title and "instagram" not in og_title.lower()[:12]:
                    result["caption"] = og_title[:240]

            if result["thumbnail_url"] and result["video_url"]:
                break
        except requests.RequestException:
            continue

    if not result["thumbnail_url"] and not result["video_url"]:
        result["warning"] = (
            "Instagram blocks raw image/MP4 extraction without a Graph API token, so the official Instagram Reel Embed "
            "is loaded directly below (upload an MP4 or cover image only if you want custom volume slider controls)."
        )
    elif result["thumbnail_url"] and not result["video_url"]:
        result["warning"] = (
            "Thumbnail loaded! Instagram limits direct MP4 streams on external sites — "
            "upload an MP4 if you want custom volume slider controls, or play the inline Instagram embed directly."
        )

    return result


def normalize_reel(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    title = str(data.get("title", "")).strip()
    if not title:
        raise ValueError("Reel title is required.")

    raw_ig = str(data.get("instagram_url", "")).strip()
    raw_video = str(data.get("video_url", "")).strip()

    parsed_ig = parse_instagram_reel(raw_ig) if raw_ig else None
    if raw_ig and not parsed_ig:
        raise ValueError("Instagram URL must be a valid instagram.com/reel/... or instagram.com/p/... link.")

    canonical_ig = parsed_ig["canonical_url"] if parsed_ig else ""
    embed_url = parsed_ig["embed_url"] if parsed_ig else ""
    video_url = normalize_url(raw_video, "Video URL", allow_relative=True) if raw_video else ""

    if not canonical_ig and not video_url:
        raise ValueError("Please provide an Instagram Reel URL or a direct Video MP4 URL.")

    status = str(data.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        raise ValueError("Status must be published, draft, or archived.")

    return {
        "id": str(data.get("id", "")).strip(),
        "title": title,
        "topic": str(data.get("topic", "")).strip() or "AI Education",
        "instagram_url": canonical_ig,
        "embed_url": embed_url,
        "video_url": video_url,
        "thumbnail_url": normalize_image_url(str(data.get("thumbnail_url", "")).strip()),
        "caption": str(data.get("caption", "")).strip(),
        "display_order": parse_int(data.get("display_order", 100), default=100),
        "featured": parse_bool(data.get("featured", False)),
        "status": status,
        "updated_at": utc_now_iso(),
    }


def serialize_reel_row(item: Dict[str, Any]) -> List[str]:
    return [
        str(item.get("id", "")),
        str(item.get("title", "")),
        str(item.get("topic", "")),
        str(item.get("instagram_url", "")),
        str(item.get("embed_url", "")),
        str(item.get("video_url", "")),
        str(item.get("thumbnail_url", "")),
        str(item.get("caption", "")),
        str(item.get("display_order", 100)),
        "true" if item.get("featured") else "false",
        str(item.get("status", "published")),
        str(item.get("updated_at", "")),
    ]


def deserialize_reel_row(row: Dict[str, str]) -> Dict[str, Any]:
    status = str(row.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        status = "published"
    ig_url = str(row.get("instagram_url", "")).strip()
    embed_url = str(row.get("embed_url", "")).strip()
    if ig_url and not embed_url:
        parsed = parse_instagram_reel(ig_url)
        if parsed:
            embed_url = parsed["embed_url"]
    return {
        "id": str(row.get("id", "")).strip(),
        "title": str(row.get("title", "")).strip(),
        "topic": str(row.get("topic", "")).strip() or "AI Education",
        "instagram_url": ig_url,
        "embed_url": embed_url,
        "video_url": normalize_url(str(row.get("video_url", "")).strip(), "Video URL", allow_relative=True) if str(row.get("video_url", "")).strip() else "",
        "thumbnail_url": normalize_image_url(str(row.get("thumbnail_url", "")).strip()),
        "caption": str(row.get("caption", "")).strip(),
        "display_order": parse_int(row.get("display_order", 100), default=100),
        "featured": parse_bool(row.get("featured", False)),
        "status": status,
        "updated_at": str(row.get("updated_at", "")).strip(),
    }


class ReelsService(BaseCollectionService):
    """Manages AI Educational Instagram Reels shown on Portfolio & Admin Dashboard."""

    def __init__(self, sheets_client: GoogleSheetsClient, cache: CacheService):
        super().__init__(
            sheets_client=sheets_client,
            cache=cache,
            worksheet_name="Reels",
            headers=REELS_HEADERS,
            cache_key="cms:reels",
            default_items=DEFAULT_REELS,
            deserializer=deserialize_reel_row,
            serializer=serialize_reel_row,
            normalizer=normalize_reel,
            id_prefix="reel",
            public_statuses=("published",),
        )
