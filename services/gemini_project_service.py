"""Gemini AI service for analyzing GitHub repositories and auto-filling portfolio project details."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests  # pyrefly: ignore[untyped-import]

from models.schemas import PROJECT_CATEGORIES, is_safe_url, normalize_category_slug, slugify

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GITHUB_API_BASE = "https://api.github.com"
GITHUB_RAW_BASE = "https://raw.githubusercontent.com"

FALLBACK_GEMINI_MODELS = (
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.7-flash",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
)

IGNORED_TREE_PREFIXES = (
    ".git/",
    "node_modules/",
    "__pycache__/",
    ".venv/",
    "venv/",
    "dist/",
    "build/",
    ".next/",
    ".pytest_cache/",
    ".mypy_cache/",
    "coverage/",
    "htmlcov/",
)

IGNORED_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".pt",
    ".pth",
    ".onnx",
    ".h5",
    ".pkl",
    ".joblib",
    ".safetensors",
    ".mp4",
    ".mp3",
    ".wav",
    ".woff",
    ".woff2",
    ".ttf",
    ".lock",
)

PRIORITY_CONFIG_FILES = (
    "requirements.txt",
    "pyproject.toml",
    "package.json",
    "environment.yml",
    "setup.py",
    "Pipfile",
    "Dockerfile",
    "docker-compose.yml",
    "render.yaml",
    "Procfile",
)

PRIORITY_CODE_NAMES = (
    "app.py",
    "main.py",
    "server.py",
    "run.py",
    "manage.py",
    "train.py",
    "predict.py",
    "inference.py",
    "pipeline.py",
    "model.py",
    "models.py",
    "config.py",
    "index.py",
    "index.ts",
    "index.tsx",
    "index.js",
    "app.ts",
    "app.tsx",
    "app.js",
    "App.tsx",
    "App.jsx",
    "server.ts",
    "server.js",
    "streamlit_app.py",
    "gradio_app.py",
)

AI_FILL_RESPONSE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "slug": {"type": "STRING"},
        "category": {"type": "STRING"},
        "categories": {"type": "ARRAY", "items": {"type": "STRING"}},
        "short_description": {"type": "STRING"},
        "full_description": {"type": "STRING"},
        "technologies": {"type": "ARRAY", "items": {"type": "STRING"}},
        "live_url": {"type": "STRING"},
        "docs_url": {"type": "STRING"},
        "demo_url": {"type": "STRING"},
        "image_alt": {"type": "STRING"},
        "problem_statement": {"type": "STRING"},
        "objective": {"type": "STRING"},
        "contribution": {"type": "STRING"},
        "architecture_overview": {"type": "STRING"},
        "dataset_info": {"type": "STRING"},
        "algorithms_models": {"type": "STRING"},
        "evaluation_metrics": {"type": "STRING"},
        "challenges": {"type": "STRING"},
        "solutions": {"type": "STRING"},
        "key_learnings": {"type": "STRING"},
        "future_improvements": {"type": "STRING"},
    },
    "required": [
        "title",
        "slug",
        "category",
        "categories",
        "short_description",
        "full_description",
        "technologies",
        "live_url",
        "docs_url",
        "demo_url",
        "image_alt",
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
    ],
}


class GeminiServiceError(RuntimeError):
    """Raised when GitHub inspection or Gemini API calls fail."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class GeminiProjectService:
    """Analyzes a GitHub repository and generates structured project fields via Gemini API."""

    def __init__(
        self,
        api_key: str = "",
        model: str = "gemini-3.6-flash",
        github_token: str = "",
        timeout_seconds: int = 14,
    ):
        self._configured_api_key = (api_key or "").strip()
        self._configured_model = (model or "gemini-3.6-flash").strip() or "gemini-3.6-flash"
        self._configured_github_token = (github_token or "").strip()
        self.timeout_seconds = max(8, timeout_seconds or 14)

    @property
    def api_key(self) -> str:
        return self._configured_api_key or os.environ.get("GEMINI_API_KEY", "").strip()

    @property
    def model(self) -> str:
        return os.environ.get("GEMINI_MODEL", "").strip() or self._configured_model

    @property
    def github_token(self) -> str:
        return self._configured_github_token or os.environ.get("GITHUB_TOKEN", "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    @staticmethod
    def parse_github_url(url: str) -> Tuple[str, str, str, Optional[str]]:
        """Validate a GitHub repository URL and extract (owner, repo, canonical_url, branch_hint)."""
        raw = (url or "").strip()
        if not raw:
            raise ValueError("Please enter a GitHub repository URL.")
        if not re.match(r"^https?://", raw, re.IGNORECASE) and raw.lower().startswith("github.com/"):
            raw = "https://" + raw

        parsed = urlparse(raw)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("GitHub URL must start with https://github.com/...")

        host = (parsed.netloc or "").lower().split(":")[0]
        if host not in ("github.com", "www.github.com"):
            raise ValueError("Please provide a valid github.com repository URL.")

        segments = [seg for seg in (parsed.path or "").split("/") if seg]
        if len(segments) < 2:
            raise ValueError("Please enter a full GitHub repository URL (e.g. https://github.com/owner/repo).")

        owner = segments[0].strip()
        repo = segments[1].strip()
        if repo.endswith(".git"):
            repo = repo[:-4]
        if not owner or not repo or not re.match(r"^[A-Za-z0-9_.-]+$", owner) or not re.match(r"^[A-Za-z0-9_.-]+$", repo):
            raise ValueError("Invalid GitHub owner or repository name.")

        branch_hint = None
        if len(segments) >= 4 and segments[2] in ("tree", "blob"):
            branch_hint = segments[3].strip() or None

        canonical_url = f"https://github.com/{owner}/{repo}"
        return owner, repo, canonical_url, branch_hint

    def _github_headers(self, accept: str = "application/vnd.github+json") -> Dict[str, str]:
        headers = {
            "Accept": accept,
            "User-Agent": "ShubCodeX-Portfolio-CMS/1.0",
        }
        token = self.github_token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _fetch_raw_text(self, owner: str, repo: str, branch: str, path: str, max_chars: int) -> Optional[str]:
        clean_path = path.lstrip("/")
        url = f"{GITHUB_RAW_BASE}/{owner}/{repo}/{branch}/{clean_path}"
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": "ShubCodeX-Portfolio-CMS/1.0"},
                timeout=min(12, self.timeout_seconds),
            )
            if resp.status_code != 200 or not resp.text:
                return None
            return resp.text[:max_chars]
        except requests.RequestException:
            return None

    @staticmethod
    def _select_interesting_files(tree_items: List[Dict[str, Any]], has_readme: bool) -> List[str]:
        blobs = [
            str(item.get("path", "")).strip()
            for item in tree_items
            if item.get("type") == "blob" and str(item.get("path", "")).strip()
        ]
        filtered = []
        for path in blobs:
            lower = path.lower()
            if any(lower.startswith(prefix) or f"/{prefix}" in lower for prefix in IGNORED_TREE_PREFIXES):
                continue
            if lower.endswith(IGNORED_EXTENSIONS):
                continue
            filtered.append(path)

        selected: List[str] = []
        seen = set()

        def _add(p: str) -> None:
            if p not in seen and len(selected) < 8:
                seen.add(p)
                selected.append(p)

        if not has_readme:
            for p in filtered:
                if p.lower() in ("readme.md", "readme.rst", "readme.txt"):
                    _add(p)
                    break

        lower_map = {p.lower(): p for p in filtered}
        for cfg in PRIORITY_CONFIG_FILES:
            match = lower_map.get(cfg.lower())
            if match:
                _add(match)

        for p in filtered:
            if p.lower().endswith(tuple(f"/{n.lower()}" for n in PRIORITY_CODE_NAMES)) or p.lower() in tuple(
                n.lower() for n in PRIORITY_CODE_NAMES
            ):
                _add(p)

        # Fallback: include a couple of shallow source files if almost nothing matched
        if len(selected) < 4:
            for p in filtered:
                if p.lower().endswith((".py", ".js", ".ts", ".tsx", ".jsx", ".ipynb", ".html")):
                    _add(p)

        return selected

    def _raw_fallback_context(
        self,
        owner: str,
        repo: str,
        canonical_url: str,
        branch_hint: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        """Fallback when GitHub REST API is rate-limited: probe raw files directly."""
        branches = [b for b in (branch_hint, "main", "master") if b]
        for branch in branches:
            readme = self._fetch_raw_text(owner, repo, branch, "README.md", 16000) or self._fetch_raw_text(
                owner, repo, branch, "readme.md", 16000
            )
            file_snippets: Dict[str, str] = {}
            for candidate in ("requirements.txt", "pyproject.toml", "package.json", "app.py", "main.py", "Dockerfile"):
                txt = self._fetch_raw_text(owner, repo, branch, candidate, 4000)
                if txt:
                    file_snippets[candidate] = txt
            if readme or file_snippets:
                return {
                    "owner": owner,
                    "repo": repo,
                    "full_name": f"{owner}/{repo}",
                    "canonical_url": canonical_url,
                    "default_branch": branch,
                    "description": "",
                    "homepage": "",
                    "topics": [],
                    "primary_language": "",
                    "languages": {},
                    "stars": 0,
                    "forks": 0,
                    "license": "",
                    "readme": readme or "",
                    "tree_paths": list(file_snippets.keys()),
                    "file_snippets": file_snippets,
                    "files_inspected": (1 if readme else 0) + len(file_snippets),
                }
        return None

    def fetch_github_context(self, github_url: str) -> Dict[str, Any]:
        """Fetch repository metadata, language breakdown, file tree, README, and key files from GitHub."""
        owner, repo, canonical_url, branch_hint = self.parse_github_url(github_url)
        headers = self._github_headers()

        try:
            repo_resp = requests.get(
                f"{GITHUB_API_BASE}/repos/{owner}/{repo}",
                headers=headers,
                timeout=min(15, self.timeout_seconds),
            )
        except requests.RequestException as exc:
            raise GeminiServiceError(f"Could not connect to GitHub: {exc}", status_code=502) from exc

        if repo_resp.status_code == 404:
            raise ValueError(
                f"GitHub repository '{owner}/{repo}' was not found or is private. "
                "Make sure it is public (or configure GITHUB_TOKEN for private repos)."
            )
        if repo_resp.status_code in (403, 429):
            fallback = self._raw_fallback_context(owner, repo, canonical_url, branch_hint)
            if fallback:
                return fallback
            raise GeminiServiceError(
                "GitHub API rate limit reached. Add an optional GITHUB_TOKEN in .env or try again shortly.",
                status_code=429,
            )
        if repo_resp.status_code >= 400:
            raise GeminiServiceError(f"GitHub returned HTTP {repo_resp.status_code}.", status_code=502)

        try:
            meta = repo_resp.json() or {}
        except ValueError as exc:
            raise GeminiServiceError("GitHub returned a non-JSON response. Please try again.", status_code=502) from exc
        if not isinstance(meta, dict):
            meta = {}
        default_branch = branch_hint or str(meta.get("default_branch") or "main")

        # Languages breakdown
        languages: Dict[str, int] = {}
        try:
            lang_resp = requests.get(
                f"{GITHUB_API_BASE}/repos/{owner}/{repo}/languages",
                headers=headers,
                timeout=8,
            )
            if lang_resp.status_code == 200:
                parsed_langs = lang_resp.json()
                if isinstance(parsed_langs, dict):
                    languages = parsed_langs
        except (requests.RequestException, ValueError, TypeError):
            pass

        # README via GitHub raw accept header
        readme_text = ""
        try:
            readme_resp = requests.get(
                f"{GITHUB_API_BASE}/repos/{owner}/{repo}/readme",
                headers=self._github_headers(accept="application/vnd.github.raw+json"),
                timeout=8,
            )
            if readme_resp.status_code == 200 and readme_resp.text:
                readme_text = readme_resp.text[:16000]
        except requests.RequestException:
            pass

        # Repository file tree
        tree_items: List[Dict[str, Any]] = []
        try:
            tree_resp = requests.get(
                f"{GITHUB_API_BASE}/repos/{owner}/{repo}/git/trees/{default_branch}?recursive=1",
                headers=headers,
                timeout=8,
            )
            if tree_resp.status_code == 200:
                parsed_tree = tree_resp.json() or {}
                if isinstance(parsed_tree, dict):
                    tree_items = list(parsed_tree.get("tree") or [])
        except (requests.RequestException, ValueError, TypeError):
            pass

        interesting_paths = self._select_interesting_files(tree_items, has_readme=bool(readme_text))
        file_snippets: Dict[str, str] = {}
        total_snippet_chars = 0
        raw_deadline = time.monotonic() + 12.0
        for path in interesting_paths:
            if total_snippet_chars >= 20000 or time.monotonic() >= raw_deadline:
                break
            content = self._fetch_raw_text(owner, repo, default_branch, path, max_chars=3500)
            if content:
                if not readme_text and path.lower().startswith("readme"):
                    readme_text = content[:16000]
                else:
                    file_snippets[path] = content
                    total_snippet_chars += len(content)

        tree_paths = [
            str(item.get("path", "")).strip()
            for item in tree_items
            if str(item.get("path", "")).strip()
            and not any(str(item.get("path", "")).lower().startswith(p) for p in IGNORED_TREE_PREFIXES)
        ][:160]

        license_info = meta.get("license") or {}
        return {
            "owner": owner,
            "repo": repo,
            "full_name": meta.get("full_name") or f"{owner}/{repo}",
            "canonical_url": canonical_url,
            "default_branch": default_branch,
            "description": str(meta.get("description") or "").strip(),
            "homepage": str(meta.get("homepage") or "").strip(),
            "topics": [str(t).strip() for t in (meta.get("topics") or []) if str(t).strip()],
            "primary_language": str(meta.get("language") or "").strip(),
            "languages": languages,
            "stars": int(meta.get("stargazers_count") or 0),
            "forks": int(meta.get("forks_count") or 0),
            "license": str(license_info.get("name") or "") if isinstance(license_info, dict) else "",
            "readme": readme_text,
            "tree_paths": tree_paths,
            "file_snippets": file_snippets,
            "files_inspected": (1 if readme_text else 0) + len(file_snippets),
        }

    @staticmethod
    def _build_prompt(repo_ctx: Dict[str, Any], extra_notes: str = "") -> str:
        valid_cats = ", ".join(f'"{slug}" ({label})' for slug, label in PROJECT_CATEGORIES)
        total_lang_bytes = sum(repo_ctx.get("languages", {}).values()) or 1
        lang_summary = ", ".join(
            f"{lang} ({round(bytes_cnt * 100 / total_lang_bytes, 1)}%)"
            for lang, bytes_cnt in list((repo_ctx.get("languages") or {}).items())[:8]
        )
        tree_block = "\n".join(repo_ctx.get("tree_paths") or []) or "(file tree unavailable)"
        snippets_block = ""
        for path, text in (repo_ctx.get("file_snippets") or {}).items():
            snippets_block += f"\n--- FILE: {path} ---\n{text}\n"

        notes_section = f"\nAUTHOR ADDITIONAL NOTES / FOCUS:\n{extra_notes.strip()}\n" if extra_notes.strip() else ""

        return f"""You are a senior technical portfolio curator helping an AI/ML & Full-Stack Engineer populate their portfolio CMS from a GitHub repository.

Analyze the repository data below thoroughly and output clean, factual, recruiter-ready JSON strictly matching the schema.

RULES:
1. Never invent metrics, accuracies, datasets, models, or external URLs that are not supported by the repository content. If evaluation metrics or datasets do not apply (e.g., pure web app without benchmarks), set those specific fields to "" (empty string).
2. `category` MUST be one exact slug from: {valid_cats}.
3. `categories` MUST contain 1 to 3 relevant slugs from that exact same list, and must include `category`.
4. `title`: Clean human-friendly project title (max 80 chars, no raw underscores).
5. `slug`: URL-safe lowercase hyphenated slug matching the title.
6. `short_description`: Crisp 1-2 sentence portfolio card summary (~120-210 chars) explaining problem + solution + impact.
7. `full_description`: Detailed 1-2 paragraph overview of what the project does, key capabilities, and engineering value.
8. `technologies`: Array of the TOP 5 best and most representative technologies, languages, frameworks, libraries, or platforms verified in README/dependencies/code (strictly max 5 items, e.g. ["Python", "Flask", "PyTorch", "Docker", "PostgreSQL"]). Never return more than 5 items.
9. `live_url`, `docs_url`, `demo_url`: Only valid https:// URLs found in repo homepage or README that differ from the GitHub repo URL itself. Otherwise "".
10. `image_alt`: Concise accessible alt text for a future project thumbnail (e.g. "WriteFusion AI web interface and workflow preview").
11. Case study fields (`problem_statement`, `objective`, `contribution`, `architecture_overview`, `dataset_info`, `algorithms_models`, `evaluation_metrics`, `challenges`, `solutions`, `key_learnings`, `future_improvements`): Write clear, authoritative 2-4 sentence technical entries grounded in the codebase and README. Write `contribution` in first person ("Designed and implemented...").
{notes_section}
REPOSITORY METADATA:
- Repository: {repo_ctx.get("full_name")}
- Canonical URL: {repo_ctx.get("canonical_url")}
- Default Branch: {repo_ctx.get("default_branch")}
- Description: {repo_ctx.get("description") or "N/A"}
- Homepage Field: {repo_ctx.get("homepage") or "N/A"}
- Topics: {", ".join(repo_ctx.get("topics") or []) or "N/A"}
- Primary Language: {repo_ctx.get("primary_language") or "N/A"}
- Language Breakdown: {lang_summary or "N/A"}
- License: {repo_ctx.get("license") or "N/A"}

REPOSITORY FILE TREE:
{tree_block}

README CONTENT:
{repo_ctx.get("readme") or "(No README found)"}

KEY DEPENDENCY & CODE FILES:
{snippets_block or "(No additional files extracted)"}
"""

    @staticmethod
    def _extract_gemini_error(resp: requests.Response) -> str:
        try:
            body = resp.json()
            if isinstance(body, dict) and isinstance(body.get("error"), dict):
                return str(body["error"].get("message") or f"Gemini API error (HTTP {resp.status_code})")
        except ValueError:
            pass
        return f"Gemini API returned HTTP {resp.status_code}."

    def _post_gemini(self, model_name: str, payload: Dict[str, Any], key: str) -> requests.Response:
        endpoint = f"{GEMINI_API_BASE}/models/{model_name}:generateContent"
        return requests.post(
            endpoint,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": key,
            },
            json=payload,
            timeout=self.timeout_seconds,
        )

    def _call_gemini_structured(self, prompt: str) -> Tuple[Dict[str, Any], str, List[str]]:
        key = self.api_key
        if not key:
            raise GeminiServiceError(
                "GEMINI_API_KEY is not configured. Add GEMINI_API_KEY in your .env file (and Render Environment Variables).",
                status_code=400,
            )

        candidates_order: List[str] = []
        for candidate in (self.model, *FALLBACK_GEMINI_MODELS):
            clean = (candidate or "").strip()
            if clean and clean not in candidates_order:
                candidates_order.append(clean)

        base_generation_config: Dict[str, Any] = {
            "temperature": 0.25,
            "responseMimeType": "application/json",
            "responseSchema": AI_FILL_RESPONSE_SCHEMA,
        }
        payload_with_thinking = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                **base_generation_config,
                "thinkingConfig": {"thinkingLevel": "low"},
            },
        }
        payload_plain = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": base_generation_config,
        }

        deadline = time.monotonic() + 55.0
        attempted: List[str] = []
        errors: List[str] = []
        last_status = 502

        for model_name in candidates_order:
            if attempted and time.monotonic() >= deadline:
                logger.warning("Gemini fallback time budget reached after attempts: %s", attempted)
                break
            attempted.append(model_name)

            try:
                resp = self._post_gemini(model_name, payload_with_thinking, key)
                if resp.status_code == 400 and "thinking" in self._extract_gemini_error(resp).lower():
                    resp = self._post_gemini(model_name, payload_plain, key)
            except requests.RequestException as exc:
                err_msg = f"{model_name}: {exc}"
                errors.append(err_msg)
                last_status = 504 if isinstance(exc, requests.Timeout) else 502
                logger.warning("Gemini request error on '%s', trying next fallback: %s", model_name, exc)
                continue

            if resp.status_code in (401, 403):
                raise GeminiServiceError(
                    f"Gemini API authentication failed: {self._extract_gemini_error(resp)}",
                    status_code=401,
                )

            if resp.status_code in (404, 429, 500, 502, 503, 504):
                err_detail = self._extract_gemini_error(resp)
                errors.append(f"{model_name} (HTTP {resp.status_code}): {err_detail}")
                last_status = resp.status_code if resp.status_code in (429, 503) else 502
                logger.warning(
                    "Gemini model '%s' failed with HTTP %s, trying next fallback: %s",
                    model_name,
                    resp.status_code,
                    err_detail,
                )
                continue

            if resp.status_code >= 400:
                err_detail = self._extract_gemini_error(resp)
                errors.append(f"{model_name} (HTTP {resp.status_code}): {err_detail}")
                logger.warning("Gemini model '%s' returned HTTP %s, trying next fallback.", model_name, resp.status_code)
                continue

            try:
                data = resp.json() or {}
            except ValueError as exc:
                errors.append(f"{model_name}: non-JSON API response ({exc})")
                logger.warning("Gemini model '%s' returned non-JSON HTTP %s body.", model_name, resp.status_code)
                continue
            if not isinstance(data, dict):
                errors.append(f"{model_name}: unexpected response format")
                continue

            text_parts: List[str] = []
            for cand in data.get("candidates") or []:
                content = cand.get("content") or {}
                for part in content.get("parts") or []:
                    if isinstance(part, dict) and part.get("text"):
                        text_parts.append(str(part["text"]))
            raw_json = "".join(text_parts).strip()
            if not raw_json:
                finish_reason = ""
                if data.get("candidates"):
                    finish_reason = str(data["candidates"][0].get("finishReason") or "")
                errors.append(
                    f"{model_name}: empty response{f' ({finish_reason})' if finish_reason else ''}"
                )
                logger.warning("Gemini model '%s' returned empty response, trying next fallback.", model_name)
                continue

            cleaned_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_json, flags=re.IGNORECASE).strip()
            try:
                parsed = json.loads(cleaned_json)
            except json.JSONDecodeError as exc:
                logger.warning("Failed to parse Gemini JSON on '%s': %s", model_name, raw_json[:250])
                errors.append(f"{model_name}: invalid JSON ({exc})")
                continue

            if not isinstance(parsed, dict):
                errors.append(f"{model_name}: unexpected non-object JSON")
                continue
            return parsed, model_name, attempted

        summary_err = errors[-1] if errors else "Gemini API request failed."
        raise GeminiServiceError(
            f"All tried Gemini models ({', '.join(attempted)}) failed. Last error: {summary_err}",
            status_code=last_status,
        )

    @staticmethod
    def _clean_external_url(candidate: Any, github_canonical: str) -> str:
        val = str(candidate or "").strip()
        if not val or val.lower() in ("n/a", "none", "null", "na"):
            return ""
        if not is_safe_url(val, allow_relative=False):
            return ""
        if any(bad in val.lower() for bad in ("example.com", "your-app.", "localhost", "127.0.0.1")):
            return ""
        if val.rstrip("/").lower() == github_canonical.rstrip("/").lower():
            return ""
        return val

    @classmethod
    def _sanitize_fields(cls, raw: Dict[str, Any], repo_ctx: Dict[str, Any]) -> Dict[str, Any]:
        valid_slugs = {slug for slug, _ in PROJECT_CATEGORIES}
        canonical_github = repo_ctx["canonical_url"]

        title = str(raw.get("title") or repo_ctx.get("repo") or "Untitled Project").strip()
        title = re.sub(r"\s+", " ", title)[:160]
        slug = slugify(str(raw.get("slug") or title))

        primary_cat = normalize_category_slug(str(raw.get("category") or ""))
        if primary_cat not in valid_slugs:
            primary_cat = "machine-learning"

        raw_cats = raw.get("categories") if isinstance(raw.get("categories"), list) else []
        categories: List[str] = []
        for c in raw_cats:
            norm = normalize_category_slug(str(c))
            if norm in valid_slugs and norm not in categories:
                categories.append(norm)
        if primary_cat not in categories:
            categories.insert(0, primary_cat)
        categories = categories[:4]

        short_desc = re.sub(r"\s+", " ", str(raw.get("short_description") or "")).strip()
        if not short_desc:
            short_desc = repo_ctx.get("description") or f"{title} built with open-source technologies."
        full_desc = str(raw.get("full_description") or "").strip() or short_desc

        techs_raw = raw.get("technologies") if isinstance(raw.get("technologies"), list) else []
        technologies: List[str] = []
        seen_tech = set()
        for t in techs_raw:
            clean_t = str(t).strip()
            if clean_t and clean_t.lower() not in seen_tech:
                seen_tech.add(clean_t.lower())
                technologies.append(clean_t)
                if len(technologies) >= 5:
                    break

        homepage_fallback = repo_ctx.get("homepage") or ""
        live_url = cls._clean_external_url(raw.get("live_url") or homepage_fallback, canonical_github)
        docs_url = cls._clean_external_url(raw.get("docs_url"), canonical_github)
        demo_url = cls._clean_external_url(raw.get("demo_url"), canonical_github)

        image_alt = re.sub(r"\s+", " ", str(raw.get("image_alt") or "")).strip() or f"{title} preview"

        def _text(key: str) -> str:
            val = str(raw.get(key) or "").strip()
            return "" if val.lower() in ("n/a", "none", "null") else val

        # Strictly exclude manual fields (thumbnail_url, screenshots, video_url, shorts_url, status, sort_order, featured, pinned)
        return {
            "title": title,
            "slug": slug,
            "category": primary_cat,
            "categories": categories,
            "short_description": short_desc,
            "full_description": full_desc,
            "technologies": technologies,
            "github_url": canonical_github,
            "live_url": live_url,
            "docs_url": docs_url,
            "demo_url": demo_url,
            "image_alt": image_alt,
            "problem_statement": _text("problem_statement"),
            "objective": _text("objective"),
            "contribution": _text("contribution"),
            "architecture_overview": _text("architecture_overview"),
            "dataset_info": _text("dataset_info"),
            "algorithms_models": _text("algorithms_models"),
            "evaluation_metrics": _text("evaluation_metrics"),
            "challenges": _text("challenges"),
            "solutions": _text("solutions"),
            "key_learnings": _text("key_learnings"),
            "future_improvements": _text("future_improvements"),
        }

    def analyze_github_repo(self, github_url: str, extra_notes: str = "") -> Dict[str, Any]:
        """Inspect a GitHub repository and return AI-generated project fields + metadata."""
        if not self.is_configured:
            raise GeminiServiceError(
                "GEMINI_API_KEY is not configured. Add GEMINI_API_KEY in .env (and Render Env Vars) to enable AI Auto-Fill.",
                status_code=400,
            )

        repo_ctx = self.fetch_github_context(github_url)
        prompt = self._build_prompt(repo_ctx, extra_notes=extra_notes)
        raw_fields, model_used, attempted_models = self._call_gemini_structured(prompt)
        sanitized = self._sanitize_fields(raw_fields, repo_ctx)

        return {
            "fields": sanitized,
            "meta": {
                "repo_full_name": repo_ctx["full_name"],
                "default_branch": repo_ctx["default_branch"],
                "files_inspected": repo_ctx["files_inspected"],
                "stars": repo_ctx["stars"],
                "model_used": model_used,
                "primary_model": self.model,
                "fallback_used": model_used != self.model,
                "attempted_models": attempted_models,
            },
        }

    def test_connection(self) -> Tuple[bool, str]:
        """Verify Gemini API key and reachability without consuming generation tokens."""
        key = self.api_key
        if not key:
            return False, "GEMINI_API_KEY is not configured in .env or environment variables."
        try:
            resp = requests.get(
                f"{GEMINI_API_BASE}/models",
                headers={"x-goog-api-key": key},
                timeout=12,
            )
            if resp.status_code == 200:
                models = (resp.json() or {}).get("models") or []
                return True, f"Connected to Gemini API! ({len(models)} models available · Default: {self.model})"
            return False, self._extract_gemini_error(resp)
        except requests.RequestException as exc:
            return False, f"Could not reach Gemini API: {exc}"
