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
    parse_project_video,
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
    if cleaned.lower().startswith(("instagram.com/", "www.instagram.com/", "instagr.am/")):
        cleaned = f"https://{cleaned}"
    if "/share/" not in cleaned.lower():
        return cleaned
    try:
        resp = requests.get(cleaned, headers=_IG_HEADERS, timeout=timeout, allow_redirects=True)
        if resp.url and parse_instagram_reel(resp.url):
            return resp.url
        canon = _extract_meta_content(resp.text or "", "og:url")
        if canon and parse_instagram_reel(canon):
            return canon
    except requests.RequestException:
        pass
    return cleaned


def _is_valid_media_thumb(url: str) -> bool:
    u = (url or "").strip().lower()
    return u.startswith(("http://", "https://")) and "static.cdninstagram.com/rsrc.php" not in u


def _infer_reel_source(raw_url: str) -> Optional[Dict[str, str]]:
    """Detect whether a Reel source URL is YouTube (Shorts/Video) or Instagram."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return None
    if cleaned.lower().startswith(("youtube.com/", "www.youtube.com/", "m.youtube.com/", "youtu.be/")):
        cleaned = f"https://{cleaned}"
    elif cleaned.lower().startswith(("instagram.com/", "www.instagram.com/", "instagr.am/")):
        cleaned = f"https://{cleaned}"

    yt = parse_project_video(cleaned, mode="shorts")
    if yt:
        vid = yt["video_id"]
        canonical = f"https://www.youtube.com/shorts/{vid}" if yt.get("kind") == "shorts" else f"https://www.youtube.com/watch?v={vid}"
        return {
            "provider": "youtube",
            "shortcode": vid,
            "video_id": vid,
            "canonical_url": canonical,
            "embed_url": yt["embed_url"],
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        }

    ig = parse_instagram_reel(cleaned)
    if ig:
        return {
            "provider": "instagram",
            "shortcode": ig["shortcode"],
            "video_id": "",
            "canonical_url": ig["canonical_url"],
            "embed_url": ig["embed_url"],
            "embed_captioned_url": ig["embed_captioned_url"],
            "thumbnail_url": "",
        }
    return None


def fetch_instagram_reel_metadata(reel_url: str, timeout: int = 6) -> Dict[str, Any]:
    """Resolve YouTube Shorts/Video or Instagram Reel URL into embed, title, and thumbnail metadata."""
    cleaned_input = (reel_url or "").strip()
    if cleaned_input.lower().startswith(("youtube.com/", "www.youtube.com/", "m.youtube.com/", "youtu.be/")):
        cleaned_input = f"https://{cleaned_input}"

    yt_source = _infer_reel_source(cleaned_input)
    if yt_source and yt_source["provider"] == "youtube":
        vid = yt_source["video_id"]
        title = ""
        author = ""
        thumb_url = yt_source["thumbnail_url"]
        try:
            oe = requests.get(
                "https://www.youtube.com/oembed",
                params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"},
                timeout=timeout,
            )
            if oe.ok:
                oe_json = oe.json() or {}
                title = str(oe_json.get("title") or "").strip()[:140]
                author = str(oe_json.get("author_name") or "").strip()
                oe_thumb = str(oe_json.get("thumbnail_url") or "").strip()
                if oe_thumb.startswith(("http://", "https://")):
                    thumb_url = oe_thumb
        except requests.RequestException:
            pass

        return {
            "provider": "youtube",
            "shortcode": vid,
            "video_id": vid,
            "youtube_video_id": vid,
            "instagram_url": yt_source["canonical_url"],
            "source_url": yt_source["canonical_url"],
            "embed_url": yt_source["embed_url"],
            "thumbnail_url": thumb_url,
            "video_url": "",
            "title": title,
            "caption": f"By {author}" if author else "",
            "warning": "",
        }

    resolved_input = _resolve_instagram_share_url(reel_url, timeout=timeout)
    parsed = parse_instagram_reel(resolved_input)
    if not parsed:
        raise ValueError(
            "Please enter a valid YouTube Shorts/Video link (youtube.com/shorts/..., youtu.be/...) "
            "or Instagram Reel link (instagram.com/reel/...)."
        )

    result: Dict[str, Any] = {
        "provider": "instagram",
        "shortcode": parsed["shortcode"],
        "video_id": "",
        "youtube_video_id": "",
        "instagram_url": parsed["canonical_url"],
        "source_url": parsed["canonical_url"],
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

    candidates: List[str] = []
    for url_cand in (parsed["embed_captioned_url"], parsed["embed_url"], parsed["canonical_url"], resolved_input):
        if url_cand and url_cand not in candidates:
            candidates.append(url_cand)

    for candidate in candidates:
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

    raw_ig = str(data.get("instagram_url") or data.get("source_url") or "").strip()
    raw_video = str(data.get("video_url", "")).strip()

    parsed_src = _infer_reel_source(raw_ig) if raw_ig else None
    if raw_ig and not parsed_src:
        raise ValueError(
            "Reel URL must be a valid YouTube link (youtube.com/shorts/..., youtu.be/...) "
            "or Instagram Reel link (instagram.com/reel/...)."
        )

    canonical_ig = parsed_src["canonical_url"] if parsed_src else ""
    embed_url = parsed_src["embed_url"] if parsed_src else ""
    video_url = normalize_url(raw_video, "Video URL", allow_relative=True) if raw_video else ""

    if not canonical_ig and not video_url:
        raise ValueError("Please provide a YouTube/Instagram Reel URL or a direct Video MP4 URL.")

    status = str(data.get("status", "published")).strip().lower()
    if status not in VALID_ITEM_STATUSES:
        raise ValueError("Status must be published, draft, or archived.")

    thumb_url = normalize_image_url(str(data.get("thumbnail_url", "")).strip())
    if not thumb_url and parsed_src and parsed_src.get("thumbnail_url"):
        thumb_url = parsed_src["thumbnail_url"]

    return {
        "id": str(data.get("id", "")).strip(),
        "title": title,
        "topic": str(data.get("topic", "")).strip() or "AI Education",
        "instagram_url": canonical_ig,
        "embed_url": embed_url,
        "video_url": video_url,
        "thumbnail_url": thumb_url,
        "caption": str(data.get("caption", "")).strip(),
        "display_order": parse_int(data.get("display_order", 100), default=100),
        "featured": parse_bool(data.get("featured", False)),
        "status": status,
        "updated_at": utc_now_iso(),
        "provider": parsed_src["provider"] if parsed_src else ("mp4" if video_url else "instagram"),
        "youtube_video_id": parsed_src["video_id"] if parsed_src else "",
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
    parsed_src = _infer_reel_source(ig_url) if ig_url else None
    if parsed_src and not embed_url:
        embed_url = parsed_src["embed_url"]
    raw_vid = str(row.get("video_url", "")).strip()
    video_url = normalize_url(raw_vid, "Video URL", allow_relative=True) if raw_vid else ""
    thumb_url = normalize_image_url(str(row.get("thumbnail_url", "")).strip())
    if not thumb_url and parsed_src and parsed_src.get("thumbnail_url"):
        thumb_url = parsed_src["thumbnail_url"]
    yt_id = parsed_src["video_id"] if parsed_src else ""
    if not yt_id and "youtube.com/embed/" in embed_url:
        m = re.search(r"/embed/([a-zA-Z0-9_-]{6,})", embed_url)
        if m:
            yt_id = m.group(1)
    provider = parsed_src["provider"] if parsed_src else ("youtube" if yt_id else ("mp4" if video_url else "instagram"))
    return {
        "id": str(row.get("id", "")).strip(),
        "title": str(row.get("title", "")).strip(),
        "topic": str(row.get("topic", "")).strip() or "AI Education",
        "instagram_url": ig_url,
        "embed_url": embed_url,
        "video_url": video_url,
        "thumbnail_url": thumb_url,
        "caption": str(row.get("caption", "")).strip(),
        "display_order": parse_int(row.get("display_order", 100), default=100),
        "featured": parse_bool(row.get("featured", False)),
        "status": status,
        "updated_at": str(row.get("updated_at", "")).strip(),
        "provider": provider,
        "youtube_video_id": yt_id,
    }


class ReelsService(BaseCollectionService):
    """Manages AI Educational Instagram/YouTube Reels shown on Portfolio & Admin Dashboard."""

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

    def find_duplicate(self, payload: Dict[str, Any], exclude_id: str = "") -> Optional[Dict[str, Any]]:
        """Return an existing reel if the same YouTube ID, Instagram shortcode, or video URL is already uploaded."""
        raw_source = str(payload.get("instagram_url") or payload.get("source_url") or "").strip()
        raw_video = str(payload.get("video_url") or "").strip()
        incoming_src = _infer_reel_source(raw_source) if raw_source else None
        in_vid = incoming_src.get("video_id", "") if incoming_src else ""
        in_provider = incoming_src.get("provider", "") if incoming_src else ""
        in_short = incoming_src.get("shortcode", "") if (incoming_src and in_provider == "instagram") else ""
        in_canon = (incoming_src.get("canonical_url", "") if incoming_src else raw_source).rstrip("/").lower()
        in_mp4 = raw_video.rstrip("/").lower()

        if not any((in_vid, in_short, in_canon, in_mp4)):
            return None

        items, err = self.list_all()
        if err and not items:
            return None

        clean_exclude = str(exclude_id or "").strip()
        for existing in items:
            ex_id = str(existing.get("id", "")).strip()
            if clean_exclude and ex_id == clean_exclude:
                continue

            ex_raw = str(existing.get("instagram_url") or "").strip()
            ex_src = _infer_reel_source(ex_raw) if ex_raw else None
            ex_vid = str(existing.get("youtube_video_id") or (ex_src.get("video_id", "") if ex_src else "")).strip()
            ex_provider = ex_src.get("provider", "") if ex_src else ""
            ex_short = ex_src.get("shortcode", "") if (ex_src and ex_provider == "instagram") else ""
            ex_canon = (ex_src.get("canonical_url", "") if ex_src else ex_raw).rstrip("/").lower()
            ex_mp4 = str(existing.get("video_url") or "").strip().rstrip("/").lower()

            if (
                (in_vid and ex_vid and in_vid == ex_vid)
                or (in_short and ex_short and in_short == ex_short)
                or (in_canon and ex_canon and in_canon == ex_canon)
                or (in_mp4 and ex_mp4 and in_mp4 == ex_mp4)
            ):
                return existing
        return None

    def create(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        dup = self.find_duplicate(payload)
        if dup:
            raise ValueError(f"This reel is already uploaded ('{dup.get('title') or dup.get('id')}').")
        return super().create(payload)

    def update(self, item_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        dup = self.find_duplicate(payload, exclude_id=item_id)
        if dup:
            raise ValueError(f"This reel link is already uploaded ('{dup.get('title') or dup.get('id')}').")
        return super().update(item_id, payload)
