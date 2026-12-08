"""Profile CMS service."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from models.schemas import (
    PROFILE_HEADERS,
    normalize_file_url,
    normalize_image_url,
    normalize_url,
    utc_now_iso,
)
from services.base_cms_service import BaseSingletonService
from services.cache_service import CacheService
from services.default_seed import DEFAULT_PROFILE
from services.google_sheets import GoogleSheetsClient


def _parse_other_socials(value: Any) -> List[Dict[str, str]]:
    if isinstance(value, list):
        cleaned = []
        for item in value:
            if isinstance(item, dict) and item.get("url"):
                cleaned.append({
                    "label": str(item.get("label", "Link")).strip(),
                    "icon": str(item.get("icon", "fas fa-link")).strip(),
                    "url": str(item.get("url", "")).strip(),
                })
        return cleaned
    raw = str(value or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return _parse_other_socials(parsed)
    except json.JSONDecodeError:
        pass
    return []


def normalize_profile(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    full_name = str(data.get("full_name", "")).strip()
    if not full_name:
        raise ValueError("Full name is required.")

    other_socials = _parse_other_socials(data.get("other_social_links"))
    for item in other_socials:
        item["url"] = normalize_url(item["url"], f"Social link ({item['label']})", allow_relative=False)

    return {
        "key": "primary",
        "full_name": full_name,
        "professional_title": str(data.get("professional_title", "")).strip(),
        "short_intro": str(data.get("short_intro", "")).strip(),
        "about_heading": str(data.get("about_heading", "")).strip(),
        "about_description": str(data.get("about_description", "")).strip(),
        "location": str(data.get("location", "")).strip(),
        "email": str(data.get("email", "")).strip(),
        "phone": str(data.get("phone", "")).strip(),
        "profile_image_url": normalize_image_url(
            normalize_url(str(data.get("profile_image_url", "")), "Profile image URL", allow_relative=True)
        ),
        "resume_url": normalize_file_url(
            normalize_url(str(data.get("resume_url", "")), "Resume URL", allow_relative=True)
        ),
        "github_url": normalize_url(str(data.get("github_url", "")), "GitHub URL", allow_relative=False),
        "linkedin_url": normalize_url(str(data.get("linkedin_url", "")), "LinkedIn URL", allow_relative=False),
        "kaggle_url": normalize_url(str(data.get("kaggle_url", "")), "Kaggle URL", allow_relative=False),
        "twitter_url": normalize_url(str(data.get("twitter_url", "")), "Twitter/X URL", allow_relative=False),
        "other_social_links": other_socials,
        "updated_at": utc_now_iso(),
    }


def serialize_profile_row(profile: Dict[str, Any]) -> List[str]:
    return [
        str(profile.get("key", "primary")),
        str(profile.get("full_name", "")),
        str(profile.get("professional_title", "")),
        str(profile.get("short_intro", "")),
        str(profile.get("about_heading", "")),
        str(profile.get("about_description", "")),
        str(profile.get("location", "")),
        str(profile.get("email", "")),
        str(profile.get("phone", "")),
        str(profile.get("profile_image_url", "")),
        str(profile.get("resume_url", "")),
        str(profile.get("github_url", "")),
        str(profile.get("linkedin_url", "")),
        str(profile.get("kaggle_url", "")),
        str(profile.get("twitter_url", "")),
        json.dumps(profile.get("other_social_links", [])),
        str(profile.get("updated_at", "")),
    ]


def deserialize_profile_row(row: Dict[str, str]) -> Dict[str, Any]:
    return {
        "key": str(row.get("key", "primary")).strip() or "primary",
        "full_name": str(row.get("full_name", "")).strip(),
        "professional_title": str(row.get("professional_title", "")).strip(),
        "short_intro": str(row.get("short_intro", "")).strip(),
        "about_heading": str(row.get("about_heading", "")).strip(),
        "about_description": str(row.get("about_description", "")).strip(),
        "location": str(row.get("location", "")).strip(),
        "email": str(row.get("email", "")).strip(),
        "phone": str(row.get("phone", "")).strip(),
        "profile_image_url": normalize_image_url(str(row.get("profile_image_url", "")).strip()),
        "resume_url": normalize_file_url(str(row.get("resume_url", "")).strip()),
        "github_url": str(row.get("github_url", "")).strip(),
        "linkedin_url": str(row.get("linkedin_url", "")).strip(),
        "kaggle_url": str(row.get("kaggle_url", "")).strip(),
        "twitter_url": str(row.get("twitter_url", "")).strip(),
        "other_social_links": _parse_other_socials(row.get("other_social_links", "")),
        "updated_at": str(row.get("updated_at", "")).strip(),
    }


class ProfileService(BaseSingletonService):
    """Profile management backed by Google Sheets Profile worksheet."""

    def __init__(self, sheets_client: GoogleSheetsClient, cache: CacheService):
        super().__init__(
            sheets_client=sheets_client,
            cache=cache,
            worksheet_name="Profile",
            headers=PROFILE_HEADERS,
            cache_key="cms:profile",
            singleton_key="primary",
            default_data=DEFAULT_PROFILE,
            deserializer=deserialize_profile_row,
            serializer=serialize_profile_row,
            normalizer=normalize_profile,
        )
