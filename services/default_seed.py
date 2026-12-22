"""Minimal schema skeletons for CMS services.

All live portfolio content (Profile, Projects, Skills, Experience, Education,
Ongoing Projects, Services, and Settings) is fetched strictly from Google Sheets.
"""

from __future__ import annotations

from typing import Any, Dict, List


DEFAULT_PROFILE: Dict[str, Any] = {
    "key": "primary",
    "full_name": "",
    "professional_title": "",
    "short_intro": "",
    "about_heading": "",
    "about_description": "",
    "location": "",
    "email": "",
    "phone": "",
    "profile_image_url": "",
    "resume_url": "",
    "github_url": "",
    "linkedin_url": "",
    "kaggle_url": "",
    "twitter_url": "",
    "other_social_links": [],
    "updated_at": "",
}


DEFAULT_SETTINGS: Dict[str, Any] = {
    "key": "site_settings",
    "site_title": "Portfolio",
    "site_description": "",
    "contact_email": "",
    "social_links": {},
    "default_project_limit": 3,
    "maintenance_mode": False,
    "updated_at": "",
}


DEFAULT_SKILLS: List[Dict[str, Any]] = []
DEFAULT_EXPERIENCE: List[Dict[str, Any]] = []
DEFAULT_EDUCATION: List[Dict[str, Any]] = []
DEFAULT_SERVICES: List[Dict[str, Any]] = []
DEFAULT_PROJECTS: List[Dict[str, Any]] = []
DEFAULT_ONGOING_PROJECTS: List[Dict[str, Any]] = []
DEFAULT_REELS: List[Dict[str, Any]] = []
DEFAULT_CONTENT_PAGES: List[Dict[str, Any]] = []
