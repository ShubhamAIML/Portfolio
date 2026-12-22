"""Data schemas, validation, and worksheet column definitions for ShubCodeX CMS."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse


VALID_PROJECT_STATUSES = ("draft", "published", "archived")
VALID_ITEM_STATUSES = ("published", "draft", "archived")
VALID_SERVICE_STATUSES = ("active", "inactive", "archived")

PROJECT_CATEGORIES = [
    ("machine-learning", "Machine Learning"),
    ("deep-learning", "Deep Learning"),
    ("nlp", "NLP"),
    ("computer-vision", "Computer Vision"),
    ("generative-ai", "Generative AI"),
    ("web-app", "Web Apps"),
    ("iot-tinyml", "IoT & TinyML"),
    ("data-science", "Data Science"),
]

SKILL_CATEGORIES = [
    "Programming Languages",
    "Machine Learning",
    "Deep Learning",
    "Generative AI",
    "NLP",
    "Computer Vision",
    "Backend Development",
    "Databases",
    "Tools and Platforms",
    "IoT & Edge AI",
]

PROJECTS_HEADERS = [
    "id",
    "title",
    "slug",
    "short_description",
    "full_description",
    "category",
    "categories",
    "technologies",
    "thumbnail_url",
    "screenshots",
    "image_alt",
    "video_url",
    "github_url",
    "live_url",
    "docs_url",
    "demo_url",
    "status",
    "featured",
    "sort_order",
    "created_at",
    "updated_at",
    "problem_statement",
    "objective",
    "contribution",
    "architecture_overview",
    "dataset_info",
    "algorithms_models",
    "evaluation_metrics",
    "challenges",
    "solutions",
    "key_learnings",
    "future_improvements",
    "pinned",
    "shorts_url",
]

PROFILE_HEADERS = [
    "key",
    "full_name",
    "professional_title",
    "short_intro",
    "about_heading",
    "about_description",
    "location",
    "email",
    "phone",
    "profile_image_url",
    "resume_url",
    "github_url",
    "linkedin_url",
    "kaggle_url",
    "twitter_url",
    "other_social_links",
    "updated_at",
]

SKILLS_HEADERS = [
    "id",
    "name",
    "category",
    "proficiency",
    "icon",
    "display_order",
    "status",
    "updated_at",
]

EXPERIENCE_HEADERS = [
    "id",
    "company_name",
    "job_title",
    "employment_type",
    "location",
    "start_date",
    "end_date",
    "is_current",
    "description",
    "technologies",
    "display_order",
    "status",
    "updated_at",
]

EDUCATION_HEADERS = [
    "id",
    "degree",
    "institution",
    "field_of_study",
    "start_date",
    "end_date",
    "grade_or_score",
    "description",
    "display_order",
    "status",
    "updated_at",
]

SERVICES_HEADERS = [
    "id",
    "title",
    "description",
    "icon",
    "features",
    "starting_price",
    "currency",
    "display_order",
    "status",
    "updated_at",
]

SETTINGS_HEADERS = [
    "key",
    "site_title",
    "site_description",
    "contact_email",
    "social_links",
    "default_project_limit",
    "maintenance_mode",
    "updated_at",
]

ONGOING_PROJECTS_HEADERS = [
    "id",
    "title",
    "description",
    "icon",
    "stage_label",
    "progress",
    "technologies",
    "timeline_text",
    "display_order",
    "status",
    "updated_at",
]

REELS_HEADERS = [
    "id",
    "title",
    "topic",
    "instagram_url",
    "embed_url",
    "video_url",
    "thumbnail_url",
    "caption",
    "display_order",
    "featured",
    "status",
    "updated_at",
]

CONTENT_PAGES_HEADERS = [
    "id",
    "title",
    "slug",
    "filename",
    "html_content",
    "storage_url",
    "size_bytes",
    "status",
    "created_at",
    "updated_at",
]

VISITORS_HEADERS = ["Date", "Views"]

CONTACTS_HEADERS = [
    "Timestamp",
    "Name",
    "Email",
    "Service",
    "Mobile",
    "Message",
    "IP",
    "City",
    "Country",
    "Email Sent",
    "Status",
]


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def slugify(value: str) -> str:
    """Generate a URL-safe slug from text."""
    text = (value or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-") or "project"


def parse_bool(value: Any, default: bool = False) -> bool:
    """Safely convert strings/ints/bools into a boolean."""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def parse_int(value: Any, default: int = 0) -> int:
    """Safely convert values to integer."""
    try:
        if value is None or str(value).strip() == "":
            return default
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def parse_url_list(value: Any) -> List[str]:
    """Parse newline-separated URLs without splitting Cloudinary transforms like f_auto,q_auto."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    raw = str(value).strip()
    if not raw:
        return []
    if raw.startswith("[") and raw.endswith("]"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(v).strip() for v in parsed if str(v).strip()]
        except json.JSONDecodeError:
            pass
    parts = re.split(r"[\r\n]+|,(?=\s*(?:https?://|/|static/|\.\./static/))", raw)
    return [part.strip() for part in parts if part.strip()]


def parse_list(value: Any) -> List[str]:
    """Parse JSON array, comma-separated string, or list into clean list of strings."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    raw = str(value).strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, list):
                return [str(item).strip() for item in loaded if str(item).strip()]
        except json.JSONDecodeError:
            pass
    # Split on newline or comma
    parts = re.split(r"[\n,]+", raw)
    return [part.strip() for part in parts if part.strip()]


def parse_json_list(value: Any) -> List[Any]:
    """Parse a JSON list or return list."""
    if isinstance(value, list):
        return value
    raw = str(value or "").strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            pass
    return parse_list(raw)


def is_safe_url(url: str, allow_relative: bool = True) -> bool:
    """Validate that a URL uses http/https or safe relative path."""
    cleaned = (url or "").strip()
    if not cleaned:
        return True
    if allow_relative and (cleaned.startswith("/") or cleaned.startswith("../static/") or cleaned.startswith("static/")):
        return not cleaned.startswith("//")
    try:
        parsed = urlparse(cleaned)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def normalize_url(url: str, field_name: str = "URL", allow_relative: bool = True) -> str:
    """Validate and return stripped URL or raise ValueError."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    if not is_safe_url(cleaned, allow_relative=allow_relative):
        raise ValueError(f"{field_name} must be a valid http(s) URL" + (" or /static path" if allow_relative else "") + ".")
    return cleaned


def _extract_google_drive_file_id(url: str) -> str:
    """Extract a Google Drive file ID from common share/view/thumbnail URLs."""
    cleaned = (url or "").strip()
    if not cleaned or ("drive.google.com" not in cleaned and "docs.google.com" not in cleaned):
        return ""
    match_path = re.search(r"/file/d/([a-zA-Z0-9_-]{10,})", cleaned)
    if match_path:
        return match_path.group(1)
    match_qs = re.search(r"[?&]id=([a-zA-Z0-9_-]{10,})", cleaned)
    if match_qs:
        return match_qs.group(1)
    return ""


def convert_google_drive_url(url: str) -> str:
    """Convert Google Drive shareable links into direct embeddable image URLs."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    file_id = _extract_google_drive_file_id(cleaned)
    if file_id:
        return f"https://drive.google.com/thumbnail?id={file_id}&sz=w1200"
    return cleaned


def convert_google_drive_download_url(url: str) -> str:
    """Convert Google Drive shareable links into direct file/PDF download URLs."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    file_id = _extract_google_drive_file_id(cleaned)
    if file_id:
        return f"https://drive.google.com/uc?export=download&id={file_id}"
    return cleaned


def normalize_file_url(url: str) -> str:
    """Normalize local /static paths and Google Drive document/PDF share links."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("../static/"):
        return "/" + cleaned[3:]
    if cleaned.startswith("static/"):
        return "/" + cleaned
    return convert_google_drive_download_url(cleaned)


def normalize_image_url(url: str) -> str:
    """Normalize local relative paths and Google Drive shareable image links."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("../static/"):
        return "/" + cleaned[3:]
    if cleaned.startswith("static/"):
        return "/" + cleaned
    return convert_google_drive_url(cleaned)


def normalize_category_slug(cat: str) -> str:
    """Normalize category tokens such as 'Web-Apps' -> 'web-app' for filtering consistency."""
    c = slugify(cat)
    if c == "web-apps":
        return "web-app"
    return c


def normalize_project(data: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Validate and normalize a project record."""
    title = str(data.get("title", "")).strip()
    if not title:
        raise ValueError("Project title is required.")
    if len(title) > 160:
        raise ValueError("Project title must be 160 characters or fewer.")

    short_description = str(data.get("short_description", data.get("description", ""))).strip()
    if not short_description:
        raise ValueError("Short description is required.")

    full_description = str(data.get("full_description", "")).strip() or short_description
    project_id = str(data.get("id", "")).strip() or (str(existing.get("id", "")).strip() if existing else "")

    slug_input = str(data.get("slug", "")).strip()
    slug = slugify(slug_input or title)

    primary_cat = str(data.get("category", "")).strip()
    raw_categories = data.get("categories")
    categories_list = [normalize_category_slug(c) for c in parse_list(raw_categories) if c]
    if primary_cat:
        norm_primary = normalize_category_slug(primary_cat)
        if norm_primary and norm_primary not in categories_list:
            categories_list.insert(0, norm_primary)
    elif categories_list:
        primary_cat = categories_list[0]
    else:
        primary_cat = "machine-learning"
        categories_list = ["machine-learning"]

    # Technologies / tools can be comma-separated or list of strings or [{icon, name}]
    raw_tech = data.get("technologies", data.get("tags", []))
    tech_list: List[str] = []
    if isinstance(raw_tech, str) and raw_tech.strip().startswith("["):
        try:
            parsed_tech = json.loads(raw_tech)
            if isinstance(parsed_tech, list):
                for item in parsed_tech:
                    if isinstance(item, dict) and item.get("name"):
                        tech_list.append(str(item["name"]).strip())
                    elif str(item).strip():
                        tech_list.append(str(item).strip())
        except json.JSONDecodeError:
            tech_list = parse_list(raw_tech)
    elif isinstance(raw_tech, list):
        for item in raw_tech:
            if isinstance(item, dict) and item.get("name"):
                tech_list.append(str(item["name"]).strip())
            elif str(item).strip():
                tech_list.append(str(item).strip())
    else:
        tech_list = parse_list(raw_tech)

    thumbnail_url = normalize_image_url(
        normalize_url(str(data.get("thumbnail_url", data.get("image", ""))), "Thumbnail URL", allow_relative=True)
    )

    screenshots_raw = parse_url_list(data.get("screenshots", []))
    screenshots = [
        normalize_image_url(normalize_url(url, "Screenshot URL", allow_relative=True))
        for url in screenshots_raw
    ]

    video_url = normalize_url(str(data.get("video_url", "")), "YouTube Video URL", allow_relative=False)
    shorts_url = normalize_url(str(data.get("shorts_url", "")), "YouTube Shorts URL", allow_relative=False)
    github_url = normalize_url(str(data.get("github_url", data.get("githubUrl", ""))), "GitHub URL", allow_relative=False)
    live_url = normalize_url(str(data.get("live_url", data.get("liveUrl", ""))), "Live URL", allow_relative=False)
    docs_url = normalize_url(str(data.get("docs_url", "")), "Documentation URL", allow_relative=False)
    demo_url = normalize_url(str(data.get("demo_url", "")), "Demo URL", allow_relative=False)

    status = str(data.get("status", "draft")).strip().lower()
    if status not in VALID_PROJECT_STATUSES:
        raise ValueError(f"Status must be one of: {', '.join(VALID_PROJECT_STATUSES)}.")

    featured = parse_bool(data.get("featured", False))
    pinned = parse_bool(data.get("pinned", False))
    sort_order = parse_int(data.get("sort_order", 100), default=100)

    now = utc_now_iso()
    created_at = str(data.get("created_at", "")).strip() or (str(existing.get("created_at", "")).strip() if existing else now)
    updated_at = now

    return {
        "id": project_id,
        "title": title,
        "slug": slug,
        "short_description": short_description,
        "full_description": full_description,
        "category": normalize_category_slug(primary_cat),
        "categories": categories_list,
        "technologies": tech_list,
        "thumbnail_url": thumbnail_url,
        "screenshots": screenshots,
        "image_alt": str(data.get("image_alt", "")).strip() or f"{title} preview",
        "video_url": video_url,
        "shorts_url": shorts_url,
        "github_url": github_url,
        "live_url": live_url,
        "docs_url": docs_url,
        "demo_url": demo_url,
        "status": status,
        "featured": featured,
        "pinned": pinned,
        "sort_order": sort_order,
        "created_at": created_at,
        "updated_at": updated_at,
        # Optional case study fields
        "problem_statement": str(data.get("problem_statement", "")).strip(),
        "objective": str(data.get("objective", "")).strip(),
        "contribution": str(data.get("contribution", "")).strip(),
        "architecture_overview": str(data.get("architecture_overview", "")).strip(),
        "dataset_info": str(data.get("dataset_info", "")).strip(),
        "algorithms_models": str(data.get("algorithms_models", "")).strip(),
        "evaluation_metrics": str(data.get("evaluation_metrics", "")).strip(),
        "challenges": str(data.get("challenges", "")).strip(),
        "solutions": str(data.get("solutions", "")).strip(),
        "key_learnings": str(data.get("key_learnings", "")).strip(),
        "future_improvements": str(data.get("future_improvements", "")).strip(),
    }


def serialize_project_row(project: Dict[str, Any]) -> List[str]:
    """Convert normalized project dictionary into ordered Google Sheets row."""
    row_map = {
        "id": str(project.get("id", "")),
        "title": str(project.get("title", "")),
        "slug": str(project.get("slug", "")),
        "short_description": str(project.get("short_description", "")),
        "full_description": str(project.get("full_description", "")),
        "category": str(project.get("category", "")),
        "categories": json.dumps(project.get("categories", [])),
        "technologies": json.dumps(project.get("technologies", [])),
        "thumbnail_url": str(project.get("thumbnail_url", "")),
        "screenshots": json.dumps(project.get("screenshots", [])),
        "image_alt": str(project.get("image_alt", "")),
        "video_url": str(project.get("video_url", "")),
        "shorts_url": str(project.get("shorts_url", "")),
        "github_url": str(project.get("github_url", "")),
        "live_url": str(project.get("live_url", "")),
        "docs_url": str(project.get("docs_url", "")),
        "demo_url": str(project.get("demo_url", "")),
        "status": str(project.get("status", "draft")),
        "featured": "TRUE" if project.get("featured") else "FALSE",
        "pinned": "TRUE" if project.get("pinned") else "FALSE",
        "sort_order": str(project.get("sort_order", 100)),
        "created_at": str(project.get("created_at", "")),
        "updated_at": str(project.get("updated_at", "")),
        "problem_statement": str(project.get("problem_statement", "")),
        "objective": str(project.get("objective", "")),
        "contribution": str(project.get("contribution", "")),
        "architecture_overview": str(project.get("architecture_overview", "")),
        "dataset_info": str(project.get("dataset_info", "")),
        "algorithms_models": str(project.get("algorithms_models", "")),
        "evaluation_metrics": str(project.get("evaluation_metrics", "")),
        "challenges": str(project.get("challenges", "")),
        "solutions": str(project.get("solutions", "")),
        "key_learnings": str(project.get("key_learnings", "")),
        "future_improvements": str(project.get("future_improvements", "")),
    }
    return [row_map[col] for col in PROJECTS_HEADERS]


def deserialize_project_row(row_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Convert raw Google Sheets row dictionary into structured project dict."""
    categories = [normalize_category_slug(c) for c in parse_list(row_dict.get("categories")) if c]
    primary_cat = normalize_category_slug(str(row_dict.get("category", "")).strip())
    if primary_cat and primary_cat not in categories:
        categories.insert(0, primary_cat)
    if not primary_cat and categories:
        primary_cat = categories[0]
    if not primary_cat:
        primary_cat = "machine-learning"
        categories = ["machine-learning"]

    status = str(row_dict.get("status", "draft")).strip().lower()
    if status not in VALID_PROJECT_STATUSES:
        status = "draft"

    title = str(row_dict.get("title", "")).strip()
    slug = str(row_dict.get("slug", "")).strip() or slugify(title)
    short_desc = str(row_dict.get("short_description", "")).strip()
    full_desc = str(row_dict.get("full_description", "")).strip() or short_desc
    thumbnail_url = normalize_image_url(str(row_dict.get("thumbnail_url", "")).strip())

    return {
        "id": str(row_dict.get("id", "")).strip(),
        "title": title,
        "slug": slug,
        "short_description": short_desc,
        "full_description": full_desc,
        "category": primary_cat,
        "categories": categories,
        "technologies": parse_list(row_dict.get("technologies")),
        "thumbnail_url": thumbnail_url,
        "screenshots": [normalize_image_url(u) for u in parse_url_list(row_dict.get("screenshots"))],
        "image_alt": str(row_dict.get("image_alt", "")).strip() or f"{title} preview",
        "video_url": str(row_dict.get("video_url", "")).strip(),
        "shorts_url": str(row_dict.get("shorts_url", "")).strip(),
        "github_url": str(row_dict.get("github_url", "")).strip(),
        "live_url": str(row_dict.get("live_url", "")).strip(),
        "docs_url": str(row_dict.get("docs_url", "")).strip(),
        "demo_url": str(row_dict.get("demo_url", "")).strip(),
        "status": status,
        "featured": parse_bool(row_dict.get("featured", False)),
        "pinned": parse_bool(row_dict.get("pinned", False)),
        "sort_order": parse_int(row_dict.get("sort_order", 100), default=100),
        "created_at": str(row_dict.get("created_at", "")).strip(),
        "updated_at": str(row_dict.get("updated_at", "")).strip(),
        "problem_statement": str(row_dict.get("problem_statement", "")).strip(),
        "objective": str(row_dict.get("objective", "")).strip(),
        "contribution": str(row_dict.get("contribution", "")).strip(),
        "architecture_overview": str(row_dict.get("architecture_overview", "")).strip(),
        "dataset_info": str(row_dict.get("dataset_info", "")).strip(),
        "algorithms_models": str(row_dict.get("algorithms_models", "")).strip(),
        "evaluation_metrics": str(row_dict.get("evaluation_metrics", "")).strip(),
        "challenges": str(row_dict.get("challenges", "")).strip(),
        "solutions": str(row_dict.get("solutions", "")).strip(),
        "key_learnings": str(row_dict.get("key_learnings", "")).strip(),
        "future_improvements": str(row_dict.get("future_improvements", "")).strip(),
    }


def project_to_public_dict(project: Dict[str, Any]) -> Dict[str, Any]:
    """Return safe public projection of a published project."""
    techs = project.get("technologies", [])
    return {
        "id": project["id"],
        "title": project["title"],
        "slug": project["slug"],
        "short_description": project["short_description"],
        "description": project["short_description"],  # backward compatibility with existing frontend
        "full_description": project["full_description"],
        "category": project["category"],
        "categories": project["categories"],
        "technologies": techs,
        "tags": [{"icon": guess_tech_icon(t), "name": t} for t in techs],
        "thumbnail_url": project["thumbnail_url"],
        "image": project["thumbnail_url"],  # backward compatibility
        "image_alt": project.get("image_alt") or project["title"],
        "screenshots": project.get("screenshots", []),
        "video_url": project.get("video_url", ""),
        "shorts_url": project.get("shorts_url", ""),
        "github_url": project.get("github_url", ""),
        "githubUrl": project.get("github_url", ""),
        "live_url": project.get("live_url", ""),
        "liveUrl": project.get("live_url", ""),
        "docs_url": project.get("docs_url", ""),
        "demo_url": project.get("demo_url", ""),
        "featured": bool(project.get("featured", False)),
        "pinned": bool(project.get("pinned", False)),
        "sort_order": int(project.get("sort_order", 100)),
        "created_at": project.get("created_at", ""),
        "updated_at": project.get("updated_at", ""),
        "problem_statement": project.get("problem_statement", ""),
        "objective": project.get("objective", ""),
        "contribution": project.get("contribution", ""),
        "architecture_overview": project.get("architecture_overview", ""),
        "dataset_info": project.get("dataset_info", ""),
        "algorithms_models": project.get("algorithms_models", ""),
        "evaluation_metrics": project.get("evaluation_metrics", ""),
        "challenges": project.get("challenges", ""),
        "solutions": project.get("solutions", ""),
        "key_learnings": project.get("key_learnings", ""),
        "future_improvements": project.get("future_improvements", ""),
    }


def guess_tech_icon(name: str) -> str:
    """Map common technology/tag names to Font Awesome icon classes."""
    key = (name or "").strip().lower()
    mapping = {
        "python": "fab fa-python",
        "flask": "fas fa-flask",
        "django": "fas fa-leaf",
        "fastapi": "fas fa-bolt",
        "machine learning": "fas fa-brain",
        "scikit-learn": "fas fa-cogs",
        "tensorflow": "fas fa-brain",
        "tf & tflite": "fas fa-brain",
        "pytorch": "fas fa-fire",
        "nlp": "fas fa-language",
        "deep learning": "fas fa-network-wired",
        "computer vision": "fas fa-eye",
        "opencv": "fas fa-eye",
        "wordpress": "fab fa-wordpress",
        "php": "fab fa-php",
        "javascript": "fab fa-js",
        "html": "fab fa-html5",
        "css": "fab fa-css3-alt",
        "git": "fab fa-git-alt",
        "docker": "fab fa-docker",
        "sql": "fas fa-database",
        "postgresql": "fas fa-database",
        "mongodb": "fas fa-database",
        "rag": "fas fa-database",
        "healthcare": "fas fa-stethoscope",
        "heart disease": "fas fa-heartbeat",
        "breast cancer prediction": "fas fa-heartbeat",
        "security": "fas fa-shield-alt",
        "education": "fas fa-book",
        "e-learning": "fas fa-graduation-cap",
        "recommendation": "fas fa-thumbs-up",
        "time series": "fas fa-chart-line",
        "data analysis": "fas fa-chart-bar",
        "onnx": "fab fa-connectdevelop",
        "edge impulse": "fas fa-microchip",
        "ai": "fas fa-robot",
    }
    return mapping.get(key, "fas fa-code")


def parse_project_video(url: str, mode: str = "video") -> Optional[Dict[str, str]]:
    """Parse a YouTube Video or YouTube Shorts URL into minimal embed metadata."""
    cleaned = (url or "").strip()
    if not cleaned or not is_safe_url(cleaned, allow_relative=False):
        return None

    parsed = urlparse(cleaned)
    host = (parsed.netloc or "").lower()
    path = parsed.path or ""
    vid = ""
    detected_kind = "shorts" if mode == "shorts" else "video"

    if "youtube.com" in host:
        shorts_match = re.match(r"^/shorts/([a-zA-Z0-9_-]{6,})", path)
        if shorts_match:
            vid = shorts_match.group(1)
            detected_kind = "shorts"
        else:
            for pattern in (r"^/embed/([a-zA-Z0-9_-]{6,})", r"^/live/([a-zA-Z0-9_-]{6,})"):
                m = re.match(pattern, path)
                if m:
                    vid = m.group(1)
                    break
            if not vid:
                qs_vid = re.search(r"(?:^|[?&])v=([a-zA-Z0-9_-]{6,})", parsed.query or "")
                if qs_vid:
                    vid = qs_vid.group(1)
    elif "youtu.be" in host:
        yt_short_link = re.match(r"^/([a-zA-Z0-9_-]{6,})", path)
        if yt_short_link:
            vid = yt_short_link.group(1)

    if not vid:
        return None

    is_shorts = detected_kind == "shorts"
    return {
        "kind": "shorts" if is_shorts else "video",
        "aspect": "vertical" if is_shorts else "landscape",
        "platform": "YouTube Shorts" if is_shorts else "YouTube Video",
        "icon": "fab fa-youtube",
        "video_id": vid,
        "embed_url": (
            f"https://www.youtube.com/embed/{vid}"
            "?controls=0&cc_load_policy=0&modestbranding=1&rel=0&iv_load_policy=3&fs=0&disablekb=1&playsinline=1&enablejsapi=1"
        ),
        "original_url": cleaned,
    }


def parse_instagram_reel(url: str) -> Optional[Dict[str, str]]:
    """Parse an Instagram Reel/Post URL into canonical link, embed URL, and shortcode."""
    cleaned = (url or "").strip()
    if not cleaned:
        return None
    if cleaned.lower().startswith(("instagram.com/", "www.instagram.com/", "instagr.am/")):
        cleaned = f"https://{cleaned}"
    if not is_safe_url(cleaned, allow_relative=False):
        return None

    parsed = urlparse(cleaned)
    host = (parsed.netloc or "").lower()
    if not any(domain in host for domain in ("instagram.com", "instagr.am")):
        return None

    path = parsed.path or ""
    if re.match(r"^/(?:reels|reel)/audio(?:/|$)", path, flags=re.IGNORECASE):
        return None

    match = re.match(
        r"^/(?:(?!reel/|reels/|p/|tv/|share/)[A-Za-z0-9._]+/)?(reel|reels|p|tv)/([A-Za-z0-9_-]{5,})(?:/|$)",
        path,
    )
    if not match:
        return None

    raw_kind = match.group(1).lower()
    shortcode = match.group(2)
    if shortcode.lower() in {"audio", "videos", "tagged"}:
        return None

    media_kind = "p" if raw_kind == "p" else ("tv" if raw_kind == "tv" else "reel")
    return {
        "shortcode": shortcode,
        "canonical_url": f"https://www.instagram.com/{media_kind}/{shortcode}/",
        "embed_url": f"https://www.instagram.com/{media_kind}/{shortcode}/embed/",
        "embed_captioned_url": f"https://www.instagram.com/{media_kind}/{shortcode}/embed/captioned/",
    }
