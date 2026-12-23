"""Comprehensive test suite for ShubCodeX Portfolio CMS."""

from __future__ import annotations

import copy
import io
import os
import re
from typing import Any, Dict, List
import pytest

from app import create_app
from services.google_sheets import SheetsServiceError


class FakeWorksheet:
    """In-memory mock of a gspread Worksheet."""

    def __init__(self, title: str, rows: List[List[str]] | None = None):
        self.title = title
        self.rows: List[List[str]] = copy.deepcopy(rows) if rows else []

    def get_all_values(self) -> List[List[str]]:
        return copy.deepcopy(self.rows)

    def row_values(self, row_idx: int) -> List[str]:
        if 1 <= row_idx <= len(self.rows):
            return copy.deepcopy(self.rows[row_idx - 1])
        return []

    def append_row(self, values: List[str], value_input_option: str = "RAW") -> None:
        self.rows.append(list(values))

    def update_cell(self, row_idx: int, col_idx: int, val: Any) -> None:
        while len(self.rows) < row_idx:
            self.rows.append([])
        while len(self.rows[row_idx - 1]) < col_idx:
            self.rows[row_idx - 1].append("")
        self.rows[row_idx - 1][col_idx - 1] = str(val)

    def update(self, range_name: str, values: List[List[Any]], value_input_option: str = "RAW") -> None:
        m = re.match(r"^[A-Z]+(\d+):", range_name)
        start_row = int(m.group(1)) if m else 1
        for offset, row_vals in enumerate(values):
            idx = start_row - 1 + offset
            while len(self.rows) <= idx:
                self.rows.append([])
            self.rows[idx] = [str(v) for v in row_vals]

    def clear(self) -> None:
        self.rows = []

    def delete_rows(self, start_index: int, end_index: int | None = None) -> None:
        end_idx = end_index if end_index is not None else start_index
        del self.rows[start_index - 1 : end_idx]


class FakeSheetsClient:
    """In-memory drop-in replacement for GoogleSheetsClient in tests."""

    def __init__(self, fail_reads: bool = False):
        self.fail_reads = fail_reads
        self.worksheets: Dict[str, FakeWorksheet] = {
            "Visitors": FakeWorksheet("Visitors", [["Date", "Views"]]),
            "Contacts": FakeWorksheet(
                "Contacts",
                [["Timestamp", "Name", "Email", "Service", "Mobile", "Message", "IP", "City", "Country", "Email Sent", "Status"]],
            ),
        }

    def is_cms_configured(self) -> bool:
        return True

    def get_service_account_email(self) -> str:
        return "cms@example.iam.gserviceaccount.com"

    def reset_client(self) -> None:
        pass

    def get_primary_sheet(self, sheet_id: str) -> FakeWorksheet:
        if self.fail_reads:
            raise SheetsServiceError("Simulated Google Sheets outage.")
        if "fJ_" in sheet_id:
            return self.worksheets["Visitors"]
        return self.worksheets["Contacts"]

    def test_connection(self) -> Dict[str, Any]:
        if self.fail_reads:
            return {
                "connected": False,
                "status": "error",
                "message": "Simulated Google Sheets outage.",
                "service_account_email": "cms@example.iam.gserviceaccount.com",
                "worksheets": [],
                "checked_at": "2026-01-01 00:00:00 UTC",
            }
        return {
            "connected": True,
            "status": "connected",
            "message": "Connected to mock Google Sheets.",
            "service_account_email": "cms@example.iam.gserviceaccount.com",
            "worksheets": list(self.worksheets.keys()),
            "checked_at": "2026-01-01 00:00:00 UTC",
        }

    def ensure_worksheet(self, worksheet_name: str, headers: List[str], check_headers: bool = True) -> FakeWorksheet:
        if self.fail_reads:
            raise SheetsServiceError("Simulated Google Sheets outage.")
        if worksheet_name not in self.worksheets:
            ws = FakeWorksheet(worksheet_name, [headers])
            self.worksheets[worksheet_name] = ws
        elif not self.worksheets[worksheet_name].rows:
            self.worksheets[worksheet_name].append_row(headers)
        return self.worksheets[worksheet_name]

    def get_all_records(self, worksheet_name: str, headers: List[str], create_if_missing: bool = False) -> List[Dict[str, str]]:
        if self.fail_reads:
            raise SheetsServiceError("Simulated Google Sheets outage.")
        if worksheet_name not in self.worksheets:
            if create_if_missing:
                self.ensure_worksheet(worksheet_name, headers)
            else:
                return []
        values = self.worksheets[worksheet_name].get_all_values()
        if not values:
            return []
        sheet_headers = values[0]
        out = []
        for row in values[1:]:
            if not any(c.strip() for c in row):
                continue
            padded = list(row) + [""] * max(0, len(sheet_headers) - len(row))
            out.append({sheet_headers[i]: padded[i] for i in range(len(sheet_headers))})
        return out

    def append_record(self, worksheet_name: str, headers: List[str], row_values: List[str]) -> None:
        ws = self.ensure_worksheet(worksheet_name, headers)
        ws.append_row(row_values)

    def update_record_by_id(self, worksheet_name: str, headers: List[str], id_field: str, target_id: str, row_values: List[str]) -> bool:
        ws = self.ensure_worksheet(worksheet_name, headers)
        values = ws.get_all_values()
        if not values or id_field not in values[0]:
            return False
        id_col = values[0].index(id_field)
        for row_num, row in enumerate(values[1:], start=2):
            if id_col < len(row) and row[id_col].strip() == target_id.strip():
                ws.update(f"A{row_num}:ZZ{row_num}", [row_values])
                return True
        return False

    def upsert_singleton(self, worksheet_name: str, headers: List[str], key_field: str, key_value: str, row_values: List[str]) -> None:
        if not self.update_record_by_id(worksheet_name, headers, key_field, key_value, row_values):
            self.append_record(worksheet_name, headers, row_values)

    def replace_all_rows(self, worksheet_name: str, headers: List[str], rows: List[List[str]]) -> None:
        ws = self.ensure_worksheet(worksheet_name, headers)
        ws.clear()
        ws.append_row(headers)
        for r in rows:
            ws.append_row(r)

    def delete_record_by_id(self, worksheet_name: str, headers: List[str], id_field: str, target_id: str) -> bool:
        ws = self.ensure_worksheet(worksheet_name, headers)
        values = ws.get_all_values()
        if not values or id_field not in values[0]:
            return False
        id_col = values[0].index(id_field)
        for row_num, row in enumerate(values[1:], start=2):
            if id_col < len(row) and row[id_col].strip() == target_id.strip():
                ws.delete_rows(row_num)
                return True
        return False


@pytest.fixture()
def app_ctx(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "FLASK_SECRET_KEY": "test-secret-key",
            "ADMIN_EMAIL": "skshivam771@gmail.com",
            "ADMIN_PASSWORD": "SuperSecureTestPassword123!",
            "MAIL_USERNAME": "test@example.com",
            "MAIL_SUPPRESS_SEND": True,
            "EMAIL_WEBHOOK_URL": "",
            "EMAIL_WEBHOOK_SECRET": "",
            "RESEND_API_KEY": "",
            "RESEND_FROM_EMAIL": "",
            "PUBLIC_SNAPSHOT_PATH": str(tmp_path / "public_cache.json"),
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
            "LOGIN_MAX_ATTEMPTS": 3,
            "LOGIN_LOCKOUT_SECONDS": 60,
        }
    )

    fake_sheets = FakeSheetsClient()
    for key in (
        "project_service",
        "ongoing_projects_service",
        "reels_service",
        "content_pages_service",
        "profile_service",
        "skills_service",
        "experience_service",
        "education_service",
        "services_cms_service",
        "settings_service",
        "analytics_service",
    ):
        app.extensions[key].sheets = fake_sheets
    app.extensions["sheets_client"] = fake_sheets
    return app, fake_sheets


def _extract_csrf(html: str) -> str:
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert m, "CSRF meta tag not found in HTML"
    return m.group(1)


def _login_admin(client, password: str = "SuperSecureTestPassword123!"):
    resp = client.get("/admin")
    assert resp.status_code == 200
    login_html = resp.get_data(as_text=True)
    assert "skshivam771@gmail.com" not in login_html
    csrf = _extract_csrf(login_html)
    login_resp = client.post(
        "/admin",
        data={
            "csrf_token": csrf,
            "email": "skshivam771@gmail.com",
            "password": password,
        },
        follow_redirects=False,
    )
    return login_resp, csrf


def _seed_sample_test_records(client, csrf: str) -> None:
    """Populate mock Google Sheets via admin APIs (codebase contains zero hardcoded portfolio text)."""
    headers = {"X-CSRF-Token": csrf}
    client.post("/admin/api/profile", headers=headers, json={
        "full_name": "Test Developer",
        "about_heading": "AI Developer",
        "about_description": "Building ML systems.",
        "email": "test@example.com",
        "resume_url": "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz12345/view",
    })
    for idx, (pid, title, feat) in enumerate(
        [
            ("1", "Alpha Vision", True),
            ("2", "Beta Classifier", True),
            ("5", "Epsilon Agent", True),
        ],
        start=1,
    ):
        client.post("/admin/api/projects", headers=headers, json={
            "id": pid,
            "title": title,
            "short_description": f"{title} summary",
            "category": "machine-learning",
            "status": "published",
            "featured": feat,
            "sort_order": idx,
        })
    for idx in range(1, 4):
        client.post("/admin/api/skills", headers=headers, json={
            "id": f"skill-{idx}",
            "name": f"Skill {idx}",
            "category": "Machine Learning",
            "proficiency": 80 + idx,
            "display_order": idx,
            "status": "published",
        })
    client.post("/admin/api/education", headers=headers, json={
        "id": "edu-1",
        "degree": "B.Tech AI",
        "institution": "Test Institute",
        "start_date": "2020",
        "end_date": "2024",
        "status": "published",
    })
    client.post("/admin/api/education", headers=headers, json={
        "id": "edu-2",
        "degree": "M.Tech ML",
        "institution": "Test University",
        "start_date": "2024",
        "end_date": "2026",
        "status": "published",
    })
    client.post("/admin/api/ongoing", headers=headers, json={
        "id": "ong-1",
        "title": "Ongoing One",
        "status": "published",
        "display_order": 1,
    })
    client.post("/admin/api/ongoing", headers=headers, json={
        "id": "ong-2",
        "title": "Ongoing Two",
        "status": "published",
        "display_order": 2,
    })
    client.post("/admin/api/ongoing", headers=headers, json={
        "id": "ong-3",
        "title": "RAG Knowledge Assistant",
        "description": "RAG pipeline",
        "technologies": ["RAG", "LangChain", "Python"],
        "status": "published",
        "display_order": 3,
    })


def test_public_pages_and_visitor_tracking(app_ctx):
    app, fake_sheets = app_ctx
    client = app.test_client()

    home = client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)
    assert "ShubCodeX" in html
    assert 'id="main-projects-grid"' in html
    assert 'id="contactForm"' in html
    # Visitor logged once in fake sheet
    assert len(fake_sheets.worksheets["Visitors"].rows) == 2

    projects_page = client.get("/projects")
    assert projects_page.status_code == 200
    assert 'id="all-projects-grid"' in projects_page.get_data(as_text=True)


def test_contact_form_and_email_preservation(app_ctx, monkeypatch):
    app, fake_sheets = app_ctx
    client = app.test_client()
    sent_emails = []

    monkeypatch.setattr(app.extensions["mail"], "send", lambda msg: sent_emails.append(msg))
    resp = client.post(
        "/contact",
        data={
            "name": "Alice",
            "email": "alice@example.com",
            "service": "AI Model Development",
            "mobileNumber": "+919876543210",
            "message": "Need an ML pipeline.",
        },
    )
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "success"
    assert len(fake_sheets.worksheets["Contacts"].rows) == 2
    assert len(sent_emails) == 2


def test_admin_auth_protection_and_throttling(app_ctx):
    app, _ = app_ctx
    client = app.test_client()

    # Unauthenticated dashboard & APIs blocked
    assert client.get("/admin/dashboard").status_code == 302
    assert client.get("/admin/projects").status_code == 302
    api_unauth = client.get("/admin/api/projects")
    assert api_unauth.status_code == 401
    post_unauth = client.post("/admin/api/projects", json={"title": "Hack"})
    assert post_unauth.status_code == 401

    # Invalid password rejected & throttled after 3 attempts
    for _ in range(3):
        bad, _ = _login_admin(client, password="wrong-password")
        assert bad.status_code == 401
    throttled, _ = _login_admin(client, password="SuperSecureTestPassword123!")
    assert throttled.status_code == 429

    # Valid login on fresh IP succeeds
    good_resp = client.post(
        "/admin",
        headers={"X-Forwarded-For": "10.0.0.55"},
        data={
            "csrf_token": _extract_csrf(client.get("/admin").get_data(as_text=True)),
            "email": "skshivam771@gmail.com",
            "password": "SuperSecureTestPassword123!",
        },
        follow_redirects=False,
    )
    assert good_resp.status_code == 302
    assert "/admin/dashboard" in good_resp.headers["Location"]

    dash = client.get("/admin/dashboard")
    assert dash.status_code == 200
    assert "Dashboard Overview" in dash.get_data(as_text=True)


def test_project_cms_lifecycle_and_public_privacy(app_ctx):
    app, _ = app_ctx
    client = app.test_client()

    login_resp, _ = _login_admin(client)
    assert login_resp.status_code == 302

    dash_html = client.get("/admin/dashboard").get_data(as_text=True)
    csrf = _extract_csrf(dash_html)

    # Seed defaults first
    seed_resp = client.post("/admin/api/sheets/seed", headers={"X-CSRF-Token": csrf}, json={"overwrite": False})
    assert seed_resp.status_code == 200

    # Create a DRAFT project
    create_draft = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Secret Draft LLM",
            "short_description": "Internal draft project.",
            "category": "nlp",
            "categories": ["nlp", "generative-ai"],
            "technologies": ["Python", "Transformers"],
            "status": "draft",
            "featured": True,
        },
    )
    assert create_draft.status_code == 201
    draft_id = create_draft.get_json()["project"]["id"]

    # Public API MUST NOT return draft project
    public_all = client.get("/api/projects").get_json()["projects"]
    assert all(p["id"] != draft_id for p in public_all)
    assert client.get("/api/projects/secret-draft-llm").status_code == 404

    # Publish project -> appears publicly and in featured & category filter
    pub_resp = client.put(
        f"/admin/api/projects/{draft_id}",
        headers={"X-CSRF-Token": csrf},
        json={"status": "published", "featured": True},
    )
    assert pub_resp.status_code == 200

    public_nlp = client.get("/api/projects?category=nlp").get_json()["projects"]
    assert any(p["id"] == draft_id for p in public_nlp)
    public_featured = client.get("/api/projects?featured=true").get_json()["projects"]
    assert any(p["id"] == draft_id for p in public_featured)

    # Archive project -> disappears publicly
    arch_resp = client.post(f"/admin/api/projects/{draft_id}/archive", headers={"X-CSRF-Token": csrf})
    assert arch_resp.status_code == 200
    public_after_arch = client.get("/api/projects").get_json()["projects"]
    assert all(p["id"] != draft_id for p in public_after_arch)

    # Restore to published -> reappears
    rest_resp = client.post(
        f"/admin/api/projects/{draft_id}/restore",
        headers={"X-CSRF-Token": csrf},
        json={"status": "published"},
    )
    assert rest_resp.status_code == 200
    public_after_rest = client.get("/api/projects").get_json()["projects"]
    assert any(p["id"] == draft_id for p in public_after_rest)


def test_sheets_outage_graceful_fallback_and_cms_modules(app_ctx):
    app, fake_sheets = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))

    # Seed & populate public snapshot via API (no hardcoded text in codebase)
    client.post("/admin/api/sheets/seed", headers={"X-CSRF-Token": csrf}, json={"overwrite": False})
    _seed_sample_test_records(client, csrf)
    assert client.get("/api/projects").status_code == 200

    # Update Profile, Skills, Experience, Achievements, Services, Settings
    assert client.post("/admin/api/profile", headers={"X-CSRF-Token": csrf}, json={
        "full_name": "Shubham Kumar",
        "location": "Bengaluru, India",
    }).status_code == 200

    assert client.post("/admin/api/skills", headers={"X-CSRF-Token": csrf}, json={
        "name": "LangChain",
        "category": "Generative AI",
        "proficiency": 88,
        "status": "published",
    }).status_code == 201

    assert client.post("/admin/api/experience", headers={"X-CSRF-Token": csrf}, json={
        "company_name": "ShubCodeX Labs",
        "job_title": "ML Architect",
        "is_current": True,
        "start_date": "2026",
        "status": "published",
    }).status_code == 201

    assert client.post("/admin/api/education", headers={"X-CSRF-Token": csrf}, json={
        "degree": "M.Tech AI",
        "institution": "IIT Ropar",
        "field_of_study": "Artificial Intelligence",
        "start_date": "2024",
        "end_date": "2025",
        "status": "published",
    }).status_code == 201

    assert client.post("/admin/api/services", headers={"X-CSRF-Token": csrf}, json={
        "title": "LLM Fine-Tuning",
        "starting_price": "900",
        "status": "active",
    }).status_code == 201

    assert client.post("/admin/api/settings", headers={"X-CSRF-Token": csrf}, json={
        "site_title": "ShubCodeX AI Portfolio",
        "default_project_limit": 3,
    }).status_code == 200

    # Simulate Sheets outage + clear memory cache -> public API still serves safe snapshot
    fake_sheets.fail_reads = True
    app.extensions["cache_service"].invalidate()

    fallback_resp = client.get("/api/projects")
    assert fallback_resp.status_code == 200
    payload = fallback_resp.get_json()
    assert payload["fallback"] is True
    assert len(payload["projects"]) >= 1

    # Admin write during outage returns controlled 503 error
    err_resp = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={"title": "Outage Test", "short_description": "Should fail cleanly."},
    )
    assert err_resp.status_code == 503
    assert err_resp.get_json()["status"] == "error"


def test_all_admin_pages_reorder_validation_password_and_logout(app_ctx):
    app, _ = app_ctx
    client = app.test_client()

    admin_routes = [
        "/admin/dashboard",
        "/admin/projects",
        "/admin/projects/new",
        "/admin/ongoing",
        "/admin/profile",
        "/admin/skills",
        "/admin/experience",
        "/admin/education",
        "/admin/services",
        "/admin/requests",
        "/admin/settings",
    ]
    for route in admin_routes:
        assert client.get(route).status_code == 302

    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))
    client.post("/admin/api/sheets/seed", headers={"X-CSRF-Token": csrf}, json={"overwrite": False})
    _seed_sample_test_records(client, csrf)

    for route in admin_routes + ["/admin/projects/1/edit", "/admin/projects/1/preview"]:
        resp = client.get(route)
        assert resp.status_code == 200, f"Expected 200 for {route}, got {resp.status_code}"

    # Duplicate ID rejected
    dup_resp = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={"id": "1", "title": "Dup", "short_description": "Dup desc"},
    )
    assert dup_resp.status_code == 400

    # Unsafe URL rejected
    bad_url = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={"title": "XSS", "short_description": "Test", "live_url": "javascript:alert(1)"},
    )
    assert bad_url.status_code == 400

    # Reorder works
    reorder = client.post(
        "/admin/api/projects/reorder",
        headers={"X-CSRF-Token": csrf},
        json={"ordered_ids": ["2", "1"]},
    )
    assert reorder.status_code == 200

    # Public portfolio & health APIs
    assert client.get("/api/portfolio").status_code == 200
    assert client.get("/api/health").status_code == 200

    # Password update works and new password logs in
    pw_resp = client.post(
        "/admin/api/settings/password",
        headers={"X-CSRF-Token": csrf},
        json={
            "current_password": "SuperSecureTestPassword123!",
            "new_password": "NewEvenStrongerPassword456!",
            "confirm_password": "NewEvenStrongerPassword456!",
        },
    )
    assert pw_resp.status_code == 200
    assert pw_resp.get_json()["generated_hash"]

    # Logout invalidates session
    logout_resp = client.post("/admin/logout", data={"csrf_token": csrf}, follow_redirects=False)
    assert logout_resp.status_code == 302
    assert client.get("/admin/dashboard").status_code == 302


def test_env_loader_and_late_reload(tmp_path, monkeypatch):
    from config import load_local_env
    from services.auth_service import AuthService

    env_file = tmp_path / ".env"
    env_file.write_text(
        'ADMIN_EMAIL=skshivam771@gmail.com\nADMIN_PASSWORD=Pass@12345!\nEMPTY_KEY=\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    parsed = load_local_env(str(env_file))
    assert parsed["ADMIN_PASSWORD"] == "Pass@12345!"

    # Simulate AuthService starting before .env existed, then .env appearing
    auth = AuthService(admin_email="skshivam771@gmail.com", admin_password="")
    assert auth._password_hash == ""
    monkeypatch.setattr("config.BASE_DIR", str(tmp_path))
    assert auth.is_configured is True


def test_google_drive_image_url_conversion():
    from models.schemas import normalize_file_url, normalize_image_url

    file_id = "1AbCdEfGhIjKlMnOpQrStUvWxYz12345"
    expected_img = f"https://drive.google.com/thumbnail?id={file_id}&sz=w1200"
    expected_file = f"https://drive.google.com/uc?export=download&id={file_id}"

    assert normalize_image_url(f"https://drive.google.com/file/d/{file_id}/view?usp=sharing") == expected_img
    assert normalize_image_url(f"https://drive.google.com/open?id={file_id}") == expected_img
    assert normalize_image_url(f"https://drive.google.com/uc?export=view&id={file_id}") == expected_img
    assert normalize_image_url("https://example.com/photo.webp") == "https://example.com/photo.webp"

    assert normalize_file_url(f"https://drive.google.com/file/d/{file_id}/view?usp=sharing") == expected_file
    assert normalize_file_url(f"https://drive.google.com/open?id={file_id}") == expected_file


def test_pinned_project_always_appears_first(app_ctx):
    app, _ = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))
    _seed_sample_test_records(client, csrf)

    # Project 5 is initially after Project 1..4; pin Project 5
    pin_resp = client.put(
        "/admin/api/projects/5",
        headers={"X-CSRF-Token": csrf},
        json={"pinned": True, "featured": True},
    )
    assert pin_resp.status_code == 200
    assert pin_resp.get_json()["project"]["pinned"] is True

    # Public API & featured API must both put Project 5 first
    all_projects = client.get("/api/projects").get_json()["projects"]
    assert all_projects[0]["id"] == "5"
    featured_projects = client.get("/api/projects?featured=true").get_json()["projects"]
    assert featured_projects[0]["id"] == "5"

    # Unpin Project 5 -> Project 1 returns to first
    unpin_resp = client.put(
        "/admin/api/projects/5",
        headers={"X-CSRF-Token": csrf},
        json={"pinned": False},
    )
    assert unpin_resp.status_code == 200
    assert client.get("/api/projects").get_json()["projects"][0]["id"] == "1"


def test_skills_reorder_updates_display_order(app_ctx):
    app, _ = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))
    _seed_sample_test_records(client, csrf)

    # Reorder skill-3 before skill-1 and skill-2
    resp = client.post(
        "/admin/api/skills/reorder",
        headers={"X-CSRF-Token": csrf},
        json={"ordered_ids": ["skill-3", "skill-2", "skill-1"]},
    )
    assert resp.status_code == 200
    public_skills = client.get("/api/portfolio").get_json()["skills"]
    assert public_skills[0]["id"] == "skill-3"
    assert public_skills[1]["id"] == "skill-2"
    assert public_skills[2]["id"] == "skill-1"


def test_daily_visitors_and_customer_service_requests(app_ctx, monkeypatch):
    app, _ = app_ctx
    client = app.test_client()

    # Unauthenticated blocked
    assert client.get("/admin/requests").status_code == 302
    assert client.post("/admin/api/requests/2/status", json={"status": "Contacted"}).status_code == 401
    assert client.get("/admin/api/dashboard/projects").status_code == 401
    assert client.get("/admin/api/dashboard/visitors").status_code == 401
    assert client.get("/admin/api/dashboard/requests").status_code == 401

    # Simulate visitor & contact form submission
    assert client.get("/").status_code == 200
    monkeypatch.setattr(app.extensions["mail"], "send", lambda msg: None)
    assert client.post(
        "/contact",
        data={
            "name": "Rahul Sharma",
            "email": "rahul@example.com",
            "service": "AI Web Applications",
            "mobileNumber": "+919999888877",
            "message": "Looking to build a Flask ML dashboard.",
        },
    ).status_code == 200

    _login_admin(client)
    dash = client.get("/admin/dashboard")
    assert dash.status_code == 200
    dash_html = dash.get_data(as_text=True)
    assert "Today Visitors" in dash_html
    assert "Daily Visitors" in dash_html
    assert "Recent Service Requests" in dash_html
    # Recent Service Requests is placed at the bottom after Daily Visitors
    assert dash_html.index("Daily Visitors") < dash_html.index("Recent Service Requests")

    # Progressive post-load APIs return expected live data
    assert client.get("/admin/api/dashboard/projects").status_code == 200
    vis_json = client.get("/admin/api/dashboard/visitors").get_json()
    assert vis_json["visitor_stats"]["today_views"] == 1
    req_json = client.get("/admin/api/dashboard/requests").get_json()
    assert req_json["total_count"] == 1
    assert req_json["recent_requests"][0]["name"] == "Rahul Sharma"

    req_page = client.get("/admin/requests")
    assert req_page.status_code == 200
    req_html = req_page.get_data(as_text=True)
    assert "Rahul Sharma" in req_html
    assert "AI Web Applications" in req_html

    csrf = _extract_csrf(req_html)
    status_resp = client.post(
        "/admin/api/requests/2/status",
        headers={"X-CSRF-Token": csrf},
        json={"status": "Contacted"},
    )
    assert status_resp.status_code == 200
    assert status_resp.get_json()["request"]["status"] == "Contacted"


def test_ongoing_projects_cms_and_public_visibility(app_ctx):
    app, _ = app_ctx
    client = app.test_client()

    assert client.get("/admin/ongoing").status_code == 302
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))
    client.post("/admin/api/sheets/seed", headers={"X-CSRF-Token": csrf}, json={"overwrite": False})

    assert client.get("/admin/ongoing").status_code == 200

    # Create draft ongoing project -> hidden on homepage
    create_resp = client.post(
        "/admin/api/ongoing",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Secret Research Agent",
            "description": "Private R&D work.",
            "stage_label": "Prototype",
            "progress": 30,
            "technologies": ["LLM", "Python"],
            "timeline_text": "Expected Q4 2026",
            "status": "draft",
        },
    )
    assert create_resp.status_code == 201
    ong_id = create_resp.get_json()["item"]["id"]
    assert "Secret Research Agent" not in client.get("/").get_data(as_text=True)

    # Publish & reorder to first -> appears on homepage and /api/portfolio
    assert client.put(
        f"/admin/api/ongoing/{ong_id}",
        headers={"X-CSRF-Token": csrf},
        json={"status": "published"},
    ).status_code == 200
    assert client.post(
        "/admin/api/ongoing/reorder",
        headers={"X-CSRF-Token": csrf},
        json={"ordered_ids": [ong_id, "ong-1", "ong-2"]},
    ).status_code == 200

    assert "Secret Research Agent" in client.get("/").get_data(as_text=True)
    portfolio_ongoing = client.get("/api/portfolio").get_json()["ongoing_projects"]
    assert portfolio_ongoing[0]["id"] == ong_id

    # Archive -> disappears from homepage
    assert client.post(f"/admin/api/ongoing/{ong_id}/archive", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert "Secret Research Agent" not in client.get("/").get_data(as_text=True)


def test_promote_ongoing_project_to_projects_draft(app_ctx):
    app, _ = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))
    _seed_sample_test_records(client, csrf)

    # Promote ong-3 (RAG Knowledge Assistant) to Projects as a Draft
    resp = client.post("/admin/api/ongoing/ong-3/promote", headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 200
    payload = resp.get_json()
    new_proj = payload["project"]
    assert new_proj["title"] == "RAG Knowledge Assistant"
    assert new_proj["status"] == "draft"
    assert "nlp" in new_proj["categories"]

    # Edit page for the newly promoted project opens cleanly with banner
    edit_page = client.get(payload["redirect"])
    assert edit_page.status_code == 200
    assert "Moved from" in edit_page.get_data(as_text=True)

    # Draft is NOT public yet; ong-3 is archived so removed from public homepage ongoing list
    assert all(p["id"] != new_proj["id"] for p in client.get("/api/projects").get_json()["projects"])
    public_ongoing = client.get("/api/portfolio").get_json()["ongoing_projects"]
    assert all(o["id"] != "ong-3" for o in public_ongoing)


def test_email_service_placeholder_check_and_daily_summary(app_ctx, monkeypatch):
    app, _ = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/settings").get_data(as_text=True))

    # Placeholder MAIL_USER / MAIL_PASS should be caught cleanly
    app.config["MAIL_USERNAME"] = "your-gmail@gmail.com"
    app.config["MAIL_PASSWORD"] = "your-gmail-app-password"
    bad_email = client.post("/admin/api/email/test", headers={"X-CSRF-Token": csrf}, json={})
    assert bad_email.status_code == 400
    assert "MAIL_USER" in bad_email.get_json()["message"]

    # Valid credentials + mocked mail.send succeeds for test email & daily summary
    app.config["MAIL_USERNAME"] = "skshivam771@gmail.com"
    app.config["MAIL_PASSWORD"] = "abcd efgh ijkl mnop"
    sent = []
    monkeypatch.setattr(app.extensions["mail"], "send", lambda msg: sent.append(msg))

    ok_email = client.post("/admin/api/email/test", headers={"X-CSRF-Token": csrf}, json={})
    assert ok_email.status_code == 200
    assert app.config["MAIL_PASSWORD"] == "abcdefghijklmnop"
    assert len(sent) == 1

    # Seed & hit /send-daily-summary using the single spreadsheet
    client.post("/admin/api/sheets/seed", headers={"X-CSRF-Token": csrf}, json={"overwrite": False})
    summary_resp = client.get("/send-daily-summary")
    assert summary_resp.status_code == 200
    assert "Summary email sent" in summary_resp.get_data(as_text=True)
    assert len(sent) == 2


def test_instant_cold_shell_education_and_permanent_delete(app_ctx):
    app, fake_sheets = app_ctx
    client = app.test_client()

    # Fresh empty Google Sheet returns zero hardcoded projects/education/skills
    assert client.get("/api/projects").get_json()["projects"] == []
    empty_portfolio = client.get("/api/portfolio").get_json()
    assert empty_portfolio["education"] == []
    assert empty_portfolio["skills"] == []
    assert empty_portfolio["profile"]["full_name"] == ""

    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))
    _seed_sample_test_records(client, csrf)

    # Drive shareable Resume URL auto-converts to direct PDF download URL
    prof_data = client.get("/admin/api/profile").get_json()["profile"]
    assert prof_data["resume_url"] == "https://drive.google.com/uc?export=download&id=1AbCdEfGhIjKlMnOpQrStUvWxYz12345"

    # Cold RAM cache + missing snapshot: GET / eagerly fetches Profile first so Hero never shows skeleton
    app.extensions["cache_service"].invalidate()
    snapshot_path = app.config.get("PUBLIC_SNAPSHOT_PATH")
    if snapshot_path and os.path.exists(snapshot_path):
        os.remove(snapshot_path)
    eager_hero_resp = client.get("/")
    assert eager_hero_resp.status_code == 200
    eager_hero_html = eager_hero_resp.get_data(as_text=True)
    assert f'<span id="heroFullName">{prof_data["full_name"]}</span>' in eager_hero_html
    assert f'<p class="hero-subtitle" id="heroSubtitle">{prof_data["short_intro"]}</p>' in eager_hero_html
    assert 'data-needs-hydration="true"' in eager_hero_html

    # Cold cache + Sheets temporarily failing: admin & public pages still render shell immediately with skeletons
    app.extensions["cache_service"].invalidate()
    fake_sheets.fail_reads = True
    public_cold = client.get("/")
    assert public_cold.status_code == 200
    assert 'data-needs-hydration="true"' in public_cold.get_data(as_text=True)
    for route in ("/admin/projects", "/admin/education", "/admin/skills", "/admin/experience", "/admin/services", "/admin/ongoing", "/admin/requests", "/admin/profile", "/admin/settings"):
        r = client.get(route)
        assert r.status_code == 200, f"Cold shell render failed for {route}"
    fake_sheets.fail_reads = False

    # Hydration JSON APIs work and populate Education
    edu_list = client.get("/admin/api/education").get_json()["items"]
    assert len(edu_list) >= 2
    assert client.get("/admin/api/profile").get_json()["profile"]["full_name"]
    assert client.get("/admin/api/settings").get_json()["settings"]["site_title"]

    # Create, public visibility, and permanent delete for Education
    edu_create = client.post(
        "/admin/api/education",
        headers={"X-CSRF-Token": csrf},
        json={
            "degree": "PhD in Machine Learning",
            "institution": "IISc Bengaluru",
            "start_date": "2026",
            "end_date": "2030",
            "status": "published",
        },
    )
    assert edu_create.status_code == 201
    edu_id = edu_create.get_json()["item"]["id"]
    assert "PhD in Machine Learning" in client.get("/").get_data(as_text=True)
    assert any(e["id"] == edu_id for e in client.get("/api/portfolio").get_json()["education"])

    edu_del = client.delete(f"/admin/api/education/{edu_id}", headers={"X-CSRF-Token": csrf})
    assert edu_del.status_code == 200
    assert "PhD in Machine Learning" not in client.get("/").get_data(as_text=True)

    # Permanent delete for Project
    proj_create = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={"title": "Disposable Project", "short_description": "To be deleted", "status": "published"},
    )
    assert proj_create.status_code == 201
    pid = proj_create.get_json()["project"]["id"]
    proj_del = client.delete(f"/admin/api/projects/{pid}", headers={"X-CSRF-Token": csrf})
    assert proj_del.status_code == 200
    assert all(p["id"] != pid for p in client.get("/admin/api/projects").get_json()["projects"])

    # Permanent delete for Service Request
    fake_sheets.worksheets["Contacts"].append_row(
        ["2026-12-06 10:00:00", "Temp Lead", "temp@example.com", "Consulting", "", "Delete me", "", "-", "-", "Yes", "New"]
    )
    app.extensions["cache_service"].invalidate("analytics:requests")
    reqs = client.get("/admin/api/requests").get_json()["requests"]
    row_idx = next(r["row_index"] for r in reqs if r["name"] == "Temp Lead")
    req_del = client.delete(f"/admin/api/requests/{row_idx}", headers={"X-CSRF-Token": csrf})
    assert req_del.status_code == 200
    assert all(r["name"] != "Temp Lead" for r in client.get("/admin/api/requests").get_json()["requests"])


def test_cloudinary_upload_and_pdf_resume_endpoints(app_ctx, monkeypatch):
    app, _ = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))

    # Unconfigured Cloudinary test endpoint returns helpful 400 (isolate from local .env)
    img_svc = app.extensions["image_service"]
    img_svc.cloud_name = ""
    img_svc.api_key = ""
    img_svc.api_secret = ""
    unconf_resp = client.post("/admin/api/cloudinary/test", headers={"X-CSRF-Token": csrf}, json={})
    assert unconf_resp.status_code == 400
    assert "Cloudinary is not configured" in unconf_resp.get_json()["message"]

    # Admin pages expose Drag & Drop + File Select + Media Library upload modal and triggers
    prof_html = client.get("/admin/profile").get_data(as_text=True)
    assert 'id="uploadModalBackdrop"' in prof_html
    assert 'id="uploadModalTabs"' in prof_html
    assert 'id="uploadDropzone"' in prof_html
    assert 'id="uploadLibGrid"' in prof_html
    assert 'id="profImageUploadBtn"' in prof_html
    assert 'id="profImageLibraryBtn"' not in prof_html
    assert 'id="resumeUploadBtn"' in prof_html
    assert 'id="resumeLibraryBtn"' not in prof_html

    proj_html = client.get("/admin/projects/new").get_data(as_text=True)
    assert 'id="thumbnailUploadBtn"' in proj_html
    assert 'id="thumbnailLibraryBtn"' not in proj_html
    assert 'id="uploadScreenshotsBtn"' in proj_html
    assert 'id="screenshotsLibraryBtn"' not in proj_html

    # Non-PDF rejected on /admin/api/files/upload
    bad_file = client.post(
        "/admin/api/files/upload",
        headers={"X-CSRF-Token": csrf},
        data={"file": (io.BytesIO(b"not a pdf"), "notes.txt")},
        content_type="multipart/form-data",
    )
    assert bad_file.status_code == 400

    # Configure Cloudinary credentials on image_service and mock HTTP calls
    img_svc.cloud_name = "demo-cloud"
    img_svc.api_key = "123456"
    img_svc.api_secret = "secret123"

    class FakeHttpResp:
        def __init__(self, ok: bool, status_code: int, payload: Dict[str, Any]):
            self.ok = ok
            self.status_code = status_code
            self._payload = payload

        def json(self) -> Dict[str, Any]:
            return self._payload

    captured_urls: List[str] = []

    def fake_post(url, data=None, files=None, timeout=25):
        captured_urls.append(url)
        if "/raw/upload" in url:
            return FakeHttpResp(True, 200, {"secure_url": "https://res.cloudinary.com/demo-cloud/raw/upload/v1/shubcodex_portfolio/files/Resume.pdf"})
        return FakeHttpResp(True, 200, {"secure_url": "https://res.cloudinary.com/demo-cloud/image/upload/v1/shubcodex_portfolio/photo.png"})

    def fake_get(url, params=None, auth=None, timeout=10):
        return FakeHttpResp(True, 200, {"resources": []})

    monkeypatch.setattr("services.image_service.requests.post", fake_post)
    monkeypatch.setattr("services.image_service.requests.get", fake_get)

    ok_test = client.post("/admin/api/cloudinary/test", headers={"X-CSRF-Token": csrf}, json={})
    assert ok_test.status_code == 200
    assert "Cloudinary connected (demo-cloud)" in ok_test.get_json()["message"]

    img_up = client.post(
        "/admin/api/images/upload",
        headers={"X-CSRF-Token": csrf},
        data={"image": (io.BytesIO(b"\x89PNG\r\n\x1a\nfake"), "avatar.png")},
        content_type="multipart/form-data",
    )
    assert img_up.status_code == 200
    img_json = img_up.get_json()
    assert img_json["storage"] == "cloudinary"
    assert "/image/upload/f_auto,q_auto/" in img_json["url"]

    pdf_up = client.post(
        "/admin/api/files/upload",
        headers={"X-CSRF-Token": csrf},
        data={"file": (io.BytesIO(b"%PDF-1.4\n%fake"), "Resume.pdf")},
        content_type="multipart/form-data",
    )
    assert pdf_up.status_code == 200
    pdf_json = pdf_up.get_json()
    assert pdf_json["storage"] == "cloudinary"
    assert pdf_json["url"].endswith("Resume.pdf")
    assert any("/raw/upload" in u for u in captured_urls)


def test_cloudinary_media_library_manage_replace_delete_and_apply(app_ctx, monkeypatch):
    app, _ = app_ctx
    client = app.test_client()
    _login_admin(client)
    dash_html = client.get("/admin/dashboard").get_data(as_text=True)
    csrf = _extract_csrf(dash_html)
    assert 'id="dashWebpUploadCard"' not in dash_html

    media_html = client.get("/admin/media").get_data(as_text=True)
    assert 'id="mediaGrid"' in media_html
    assert 'id="mediaUploadBtn"' in media_html
    assert 'id="mediaOptimizeBtn"' not in media_html
    assert 'id="uploadConvertBar"' in media_html
    assert 'id="uploadOpenConverterBtn"' in media_html
    assert 'id="uploadConvertView"' in media_html
    assert 'id="uploadWebpFormat"' in media_html
    assert 'id="uploadWebpQuality"' in media_html
    assert 'id="uploadWebpMaxWidth"' in media_html
    assert 'id="uploadConvRunBtn"' in media_html
    assert 'id="uploadConvRunAllBtn"' in media_html
    assert 'id="uploadZoomPanel"' in media_html
    assert 'id="mediaPagination"' in media_html
    assert 'data-media-act="compress"' in media_html
    assert 'id="mediaLoadMoreBtn"' in media_html
    assert 'id="uploadLibPager"' in media_html
    assert 'data-media-filter="html"' in media_html
    assert 'id="applyAssetModalBackdrop"' in media_html
    assert "showConfirmModal" in media_html
    assert "/admin/api/cloudinary/assets/delete" in media_html

    img_svc = app.extensions["image_service"]
    img_svc.cloud_name = "demo-cloud"
    img_svc.api_key = "123456"
    img_svc.api_secret = "secret123"

    class FakeResp:
        def __init__(self, ok: bool, status_code: int, payload: Dict[str, Any]):
            self.ok = ok
            self.status_code = status_code
            self._payload = payload

        def json(self) -> Dict[str, Any]:
            return self._payload

    def fake_get(url, params=None, auth=None, timeout=15):
        cursor = (params or {}).get("next_cursor", "")
        if "/resources/image" in url:
            if cursor == "img_page_2":
                return FakeResp(
                    True,
                    200,
                    {
                        "resources": [
                            {
                                "public_id": "shubcodex_portfolio/cover_101",
                                "resource_type": "image",
                                "format": "webp",
                                "bytes": 18200,
                                "width": 1280,
                                "height": 720,
                                "created_at": "2026-12-05T10:00:00Z",
                                "secure_url": "https://res.cloudinary.com/demo-cloud/image/upload/v1/shubcodex_portfolio/cover_101.webp",
                            }
                        ]
                    },
                )
            return FakeResp(
                True,
                200,
                {
                    "next_cursor": "img_page_2",
                    "resources": [
                        {
                            "public_id": "shubcodex_portfolio/cover_1",
                            "resource_type": "image",
                            "format": "png",
                            "bytes": 24576,
                            "width": 1200,
                            "height": 800,
                            "created_at": "2026-12-06T12:00:00Z",
                            "secure_url": "https://res.cloudinary.com/demo-cloud/image/upload/v1/shubcodex_portfolio/cover_1.png",
                        }
                    ],
                },
            )
        if "/resources/raw" in url:
            return FakeResp(
                True,
                200,
                {
                    "resources": [
                        {
                            "public_id": "shubcodex_portfolio/files/Resume_2026.pdf",
                            "resource_type": "raw",
                            "format": "pdf",
                            "bytes": 102400,
                            "created_at": "2026-12-06T13:00:00Z",
                            "secure_url": "https://res.cloudinary.com/demo-cloud/raw/upload/v1/shubcodex_portfolio/files/Resume_2026.pdf",
                        },
                        {
                            "public_id": "shubcodex_portfolio/html/study-guide.html",
                            "resource_type": "raw",
                            "format": "",
                            "bytes": 18400,
                            "created_at": "2026-12-06T12:30:00Z",
                            "secure_url": "https://res.cloudinary.com/demo-cloud/raw/upload/v1/shubcodex_portfolio/html/study-guide.html",
                        },
                    ]
                },
            )
        return FakeResp(True, 200, {"resources": []})

    captured_posts: List[Dict[str, Any]] = []

    def fake_post(url, data=None, files=None, timeout=25):
        captured_posts.append({"url": url, "data": dict(data or {})})
        if "/destroy" in url:
            pid = (data or {}).get("public_id", "")
            if pid == "missing_file":
                return FakeResp(True, 200, {"result": "not found"})
            return FakeResp(True, 200, {"result": "ok"})
        if "/raw/upload" in url:
            return FakeResp(
                True,
                200,
                {
                    "public_id": (data or {}).get("public_id", "shubcodex_portfolio/files/notes.docx"),
                    "format": "docx",
                    "bytes": 4096,
                    "secure_url": "https://res.cloudinary.com/demo-cloud/raw/upload/v2/shubcodex_portfolio/files/notes.docx",
                },
            )
        return FakeResp(
            True,
            200,
            {
                "public_id": (data or {}).get("public_id", "shubcodex_portfolio/cover_1"),
                "format": "png",
                "bytes": 12000,
                "width": 1200,
                "height": 800,
                "secure_url": "https://res.cloudinary.com/demo-cloud/image/upload/v2/shubcodex_portfolio/cover_1.png",
            },
        )

    monkeypatch.setattr("services.image_service.requests.get", fake_get)
    monkeypatch.setattr("services.image_service.requests.post", fake_post)

    # 1. List photos + PDFs/documents + cursor pagination (100+ items)
    list_resp = client.get("/admin/api/cloudinary/assets?resource_type=all")
    assert list_resp.status_code == 200
    list_json = list_resp.get_json()
    assert list_json["stats"]["total"] == 3
    assert list_json["stats"]["images"] == 1
    assert list_json["stats"]["documents"] == 2
    assert any(a["format"] == "html" and a["filename"] == "study-guide.html" for a in list_json["assets"])
    assert list_json["has_more"] is True
    assert list_json["next_cursors"]["image"] == "img_page_2"
    assert list_json["next_cursors"]["raw"] == ""

    page2_resp = client.get("/admin/api/cloudinary/assets?resource_type=all&image_cursor=img_page_2")
    assert page2_resp.status_code == 200
    page2_json = page2_resp.get_json()
    assert page2_json["has_more"] is False
    assert page2_json["assets"][0]["public_id"] == "shubcodex_portfolio/cover_101"
    doc_asset = next(a for a in list_json["assets"] if a["kind"] == "document")
    img_asset = next(a for a in list_json["assets"] if a["kind"] == "image")
    assert "/image/upload/f_auto,q_auto/" in img_asset["url"]
    assert doc_asset["filename"] == "Resume_2026.pdf"

    # 2. Upload general document (.docx) & HTML file (.html) from Media Library + apply HTML to share link
    up_doc = client.post(
        "/admin/api/cloudinary/assets/upload",
        headers={"X-CSRF-Token": csrf},
        data={"file": (io.BytesIO(b"PK\x03\x04fake"), "Architecture_Notes.docx")},
        content_type="multipart/form-data",
    )
    assert up_doc.status_code == 200
    assert up_doc.get_json()["kind"] == "document"

    up_html = client.post(
        "/admin/api/cloudinary/assets/upload",
        headers={"X-CSRF-Token": csrf},
        data={"file": (io.BytesIO(b"<html><body>Media Lib HTML</body></html>"), "cheatsheet.html")},
        content_type="multipart/form-data",
    )
    assert up_html.status_code == 200
    assert up_html.get_json()["kind"] == "document"

    apply_html = client.post(
        "/admin/api/cloudinary/apply",
        headers={"X-CSRF-Token": csrf},
        json={
            "target": "content_page",
            "url": "https://res.cloudinary.com/demo-cloud/raw/upload/v1/shubcodex_portfolio/html/study-guide.html",
        },
    )
    assert apply_html.status_code == 200
    assert apply_html.get_json()["share_path"] == "/content/study-guide"

    # 3. Direct in-place replacement (overwrite=true, invalidate=true)
    rep_resp = client.post(
        "/admin/api/cloudinary/assets/replace",
        headers={"X-CSRF-Token": csrf},
        data={
            "public_id": "shubcodex_portfolio/cover_1",
            "resource_type": "image",
            "file": (io.BytesIO(b"\x89PNG\r\n\x1a\nnew"), "cover_v2.png"),
        },
        content_type="multipart/form-data",
    )
    assert rep_resp.status_code == 200
    rep_json = rep_resp.get_json()["asset"]
    assert "/image/upload/f_auto,q_auto/" in rep_json["url"]
    assert any(
        p["data"].get("overwrite") == "true" and p["data"].get("public_id") == "shubcodex_portfolio/cover_1"
        for p in captured_posts
    )

    # 4. Direct apply onto Profile photo, Resume PDF & Project thumbnail
    apply_photo = client.post(
        "/admin/api/cloudinary/apply",
        headers={"X-CSRF-Token": csrf},
        json={"target": "profile_image", "url": rep_json["url"]},
    )
    assert apply_photo.status_code == 200
    assert apply_photo.get_json()["profile"]["profile_image_url"] == rep_json["url"]

    apply_pdf = client.post(
        "/admin/api/cloudinary/apply",
        headers={"X-CSRF-Token": csrf},
        json={"target": "resume_pdf", "url": doc_asset["url"]},
    )
    assert apply_pdf.status_code == 200
    assert apply_pdf.get_json()["profile"]["resume_url"] == doc_asset["url"]

    proj_list = client.get("/admin/api/projects").get_json()["projects"]
    if proj_list:
        target_pid = proj_list[0]["id"]
    else:
        created_proj = client.post(
            "/admin/api/projects",
            headers={"X-CSRF-Token": csrf},
            json={"title": "Media Showcase Build", "short_description": "Seed project for media apply"},
        )
        assert created_proj.status_code == 201
        target_pid = created_proj.get_json()["project"]["id"]
    apply_proj = client.post(
        "/admin/api/cloudinary/apply",
        headers={"X-CSRF-Token": csrf},
        json={"target": "project_thumbnail", "project_id": target_pid, "url": img_asset["url"]},
    )
    assert apply_proj.status_code == 200
    assert apply_proj.get_json()["project"]["thumbnail_url"] == img_asset["url"]

    # 5. Delete permanently from Cloudinary + missing check
    del_resp = client.delete(
        "/admin/api/cloudinary/assets",
        headers={"X-CSRF-Token": csrf},
        json={"public_id": "shubcodex_portfolio/cover_1", "resource_type": "image"},
    )
    assert del_resp.status_code == 200
    assert del_resp.get_json()["deleted"] == "shubcodex_portfolio/cover_1"

    miss_resp = client.delete(
        "/admin/api/cloudinary/assets",
        headers={"X-CSRF-Token": csrf},
        json={"public_id": "missing_file", "resource_type": "image"},
    )
    assert miss_resp.status_code == 400


def test_project_detail_page_and_video_embeds(app_ctx):
    from models.schemas import PROJECTS_HEADERS, parse_project_video

    # Verify video parser supports YouTube Video & YouTube Shorts only
    yt_short = parse_project_video("https://www.youtube.com/shorts/dQw4w9WgXcQ", mode="shorts")
    assert yt_short is not None
    assert yt_short["aspect"] == "vertical"
    assert yt_short["kind"] == "shorts"
    assert yt_short["video_id"] == "dQw4w9WgXcQ"
    assert "controls=0" in yt_short["embed_url"]

    yt_std = parse_project_video("https://youtu.be/abc123XYZ", mode="video")
    assert yt_std is not None
    assert yt_std["aspect"] == "landscape"
    assert yt_std["kind"] == "video"
    assert yt_std["video_id"] == "abc123XYZ"

    # Non-YouTube links are ignored cleanly in the YouTube-only section
    assert parse_project_video("https://www.instagram.com/reel/Cx9AbCd1234/") is None

    app, fake_sheets = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))

    # Create published project with BOTH separate YouTube Video + YouTube Shorts links + full case study details
    pub_resp = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "TinyML Anomaly Detector",
            "short_description": "Edge vibration monitoring on ESP32.",
            "full_description": "End-to-end anomaly detection pipeline.\n\nRuns under 80KB RAM.",
            "category": "iot-tinyml",
            "technologies": ["TensorFlow Lite", "ESP32", "Python"],
            "video_url": "https://www.youtube.com/watch?v=DemoVid1234",
            "shorts_url": "https://www.youtube.com/shorts/DemoShrt99",
            "thumbnail_url": "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v1/cover.webp",
            "screenshots": "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v1/s1.png",
            "problem_statement": "Factory motors fail silently without early alerts.",
            "evaluation_metrics": "98.4% F1 score at 12ms latency",
            "status": "published",
            "featured": True,
        },
    )
    assert pub_resp.status_code == 201
    pub_proj = pub_resp.get_json()["project"]
    pub_slug = pub_proj["slug"]
    assert pub_proj["screenshots"] == ["https://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v1/s1.png"]

    # Updating project with Cloudinary f_auto,q_auto screenshots succeeds (no comma-split 400 error)
    # Also include thumbnail_url inside screenshots to verify thumbnail is never rendered in screenshot slides
    upd_resp = client.put(
        f"/admin/api/projects/{pub_proj['id']}",
        headers={"X-CSRF-Token": csrf},
        json={
            "screenshots": "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v1/s1.png\nhttps://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v2/s2.png\nhttps://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v1/cover.webp",
        },
    )
    assert upd_resp.status_code == 200
    assert len(upd_resp.get_json()["project"]["screenshots"]) == 3

    # Sync all project columns & rows cleanly onto Google Sheets
    sync_resp = client.post("/admin/api/projects/sync-sheet", headers={"X-CSRF-Token": csrf}, json={})
    assert sync_resp.status_code == 200
    assert fake_sheets.worksheets["Projects"].rows[0] == PROJECTS_HEADERS
    assert "shorts_url" in fake_sheets.worksheets["Projects"].rows[0]

    # Create draft project -> public detail page must return 404
    draft_resp = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={"title": "Secret Draft Build", "short_description": "Hidden draft", "status": "draft"},
    )
    assert draft_resp.status_code == 201
    draft_slug = draft_resp.get_json()["project"]["slug"]

    detail_resp = client.get(f"/projects/{pub_slug}")
    assert detail_resp.status_code == 200
    detail_html = detail_resp.get_data(as_text=True)
    assert "TinyML Anomaly Detector" in detail_html
    assert "YouTube" not in detail_html
    assert "fa-youtube" not in detail_html
    assert "Watch Video" not in detail_html
    assert "Watch Shorts" not in detail_html
    assert "copyProjectLinkBtn" not in detail_html
    assert "pd-topbar" not in detail_html
    assert 'id="pd-media-showcase"' in detail_html
    assert "pd-video-tab" in detail_html
    assert 'id="project-video"' in detail_html
    assert 'id="project-shorts"' in detail_html
    assert 'data-video-id="DemoVid1234"' in detail_html
    assert 'data-video-id="DemoShrt99"' in detail_html
    assert "pd-yt-play-btn" in detail_html
    assert "pd-yt-progress" in detail_html
    assert "pd-yt-settings-btn" in detail_html
    assert "pd-yt-fs-btn" in detail_html
    assert 'data-quality="default"' in detail_html
    assert 'data-quality="hd1080"' in detail_html
    assert "pd-yt-captions-opt" in detail_html
    assert "pdMediaCarousel" in detail_html
    assert "pd-carousel-dots" in detail_html
    assert 'data-slide-count="2"' in detail_html
    assert "1 / 2" in detail_html
    assert "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v1/s1.png" in detail_html
    assert "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v2/s2.png" in detail_html
    assert "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v1/cover.webp" not in detail_html
    assert "Cover Preview" not in detail_html

    # Project without uploaded screenshots falls back to showing its thumbnail in the carousel
    thumb_only_resp = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Thumbnail Fallback Project",
            "short_description": "No extra screenshots uploaded.",
            "category": "ai-ml",
            "thumbnail_url": "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v1/fallback-cover.webp",
            "status": "published",
        },
    )
    assert thumb_only_resp.status_code == 201
    thumb_only_slug = thumb_only_resp.get_json()["project"]["slug"]
    thumb_only_html = client.get(f"/projects/{thumb_only_slug}").get_data(as_text=True)
    assert 'data-slide-count="1"' in thumb_only_html
    assert "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto/v1/fallback-cover.webp" in thumb_only_html
    assert "Cover Preview" in thumb_only_html
    assert "pd-highlights-strip" in detail_html
    assert "pdCaseStudy" in detail_html
    assert "pd-case-doc" in detail_html
    assert "pd-case-entry" in detail_html
    vid_check = parse_project_video("https://www.youtube.com/watch?v=DemoVid1234")
    assert vid_check is not None
    assert "cc_load_policy=0" in vid_check["embed_url"]
    assert "Factory motors fail silently without early alerts." in detail_html
    assert "98.4% F1 score at 12ms latency" in detail_html
    assert "Runs under 80KB RAM." in detail_html

    assert client.get(f"/projects/{draft_slug}").status_code == 404
    assert client.get("/projects/does-not-exist-999").status_code == 404


def test_sheets_batch_loader_and_warm_cms_batch(app_ctx, monkeypatch):
    from app import warm_cms_batch
    from services.google_sheets import GoogleSheetsClient

    # Unit test single-call values_batch_get parser on GoogleSheetsClient
    class _FakeSpreadsheet:
        def __init__(self):
            self.calls = 0

        def values_batch_get(self, ranges):
            self.calls += 1
            return {
                "valueRanges": [
                    {"values": [["id", "title", "status"], ["1", "Alpha", "published"]]},
                    {"values": [["key", "site_title"], ["site_settings", "ShubCodeX"]]},
                ]
            }

    gs = GoogleSheetsClient(spreadsheet_id="sheet123")
    fake_ss = _FakeSpreadsheet()
    monkeypatch.setattr(gs, "open_spreadsheet", lambda sheet_id=None, force_refresh=False: fake_ss)
    batch = gs.get_batch_records(["Projects", "Settings"])
    assert fake_ss.calls == 1
    assert batch["Projects"] == [{"id": "1", "title": "Alpha", "status": "published"}]
    assert batch["Settings"] == [{"key": "site_settings", "site_title": "ShubCodeX"}]

    # Integration test warm_cms_batch and /admin/api/cache/refresh endpoint
    app, fake_sheets = app_ctx
    app.extensions["cache_service"].invalidate()
    warm_cms_batch(app, force_refresh=False)
    assert app.extensions["project_service"].get_cached_only() is not None
    assert app.extensions["profile_service"].get_cached_only() is not None
    assert app.extensions["settings_service"].get_cached_only() is not None
    assert app.extensions["skills_service"].get_cached_only() is not None

    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/settings").get_data(as_text=True))
    refresh_resp = client.post("/admin/api/cache/refresh", headers={"X-CSRF-Token": csrf}, json={})
    assert refresh_resp.status_code == 200
    assert refresh_resp.get_json()["status"] == "success"


def test_gemini_ai_fill_project_workflow(app_ctx, monkeypatch):
    import json as json_mod
    import requests as req_mod  # pyrefly: ignore[untyped-import]

    app, _ = app_ctx
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    app.extensions["gemini_project_service"]._configured_api_key = "test-gemini-key"
    app.extensions["gemini_project_service"]._configured_model = "gemini-3.6-flash"

    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/projects/new").get_data(as_text=True))

    # Auth & validation checks
    unauth = app.test_client().post("/admin/api/projects/ai-fill", json={"github_url": "https://github.com/ShubhamAIML/demo"})
    assert unauth.status_code == 401

    bad_url = client.post("/admin/api/projects/ai-fill", headers={"X-CSRF-Token": csrf}, json={"github_url": "https://gitlab.com/user/repo"})
    assert bad_url.status_code == 400

    class _FakeResp:
        def __init__(self, status_code=200, json_data=None, text_data=""):
            self.status_code = status_code
            self._json = json_data
            self.text = text_data if text_data else (json_mod.dumps(json_data) if json_data is not None else "")

        def json(self):
            return self._json

    gemini_captured = {}

    def _fake_get(url, headers=None, timeout=15):
        if url == "https://generativelanguage.googleapis.com/v1beta/models":
            return _FakeResp(200, {"models": [{"name": "models/gemini-3.8-flash"}]})
        if url == "https://api.github.com/repos/ShubhamAIML/vision-rag":
            return _FakeResp(
                200,
                {
                    "full_name": "ShubhamAIML/vision-rag",
                    "default_branch": "main",
                    "description": "Multimodal RAG pipeline for PDFs and charts.",
                    "homepage": "https://vision-rag.onrender.com",
                    "topics": ["rag", "computer-vision", "llm"],
                    "language": "Python",
                    "stargazers_count": 18,
                    "forks_count": 4,
                    "license": {"name": "MIT License"},
                },
            )
        if url == "https://api.github.com/repos/ShubhamAIML/vision-rag/languages":
            return _FakeResp(200, {"Python": 42000, "JavaScript": 6000})
        if url == "https://api.github.com/repos/ShubhamAIML/vision-rag/readme":
            return _FakeResp(200, text_data="# VisionRAG\nMultimodal Retrieval-Augmented Generation built with Flask & Qdrant.")
        if "git/trees/main" in url:
            return _FakeResp(
                200,
                {
                    "tree": [
                        {"type": "blob", "path": "requirements.txt"},
                        {"type": "blob", "path": "app.py"},
                        {"type": "blob", "path": "README.md"},
                    ]
                },
            )
        if url.endswith("/requirements.txt"):
            return _FakeResp(200, text_data="flask==3.0.3\ntorch>=2.2\nqdrant-client\n")
        if url.endswith("/app.py"):
            return _FakeResp(200, text_data="from flask import Flask\napp = Flask(__name__)\n")
        return _FakeResp(404, {})

    def _fake_post(url, headers=None, json=None, timeout=45):
        gemini_captured["url"] = url
        gemini_captured["headers"] = headers
        gemini_captured["payload"] = json
        structured = {
            "title": "VisionRAG Multimodal Assistant",
            "slug": "visionrag-multimodal-assistant",
            "category": "generative-ai",
            "categories": ["generative-ai", "computer-vision", "invalid-cat"],
            "short_description": "Multimodal RAG assistant indexing chart-heavy PDFs with Qdrant vector retrieval and Flask APIs.",
            "full_description": "VisionRAG extracts visual charts and text embeddings from technical PDFs for grounded QA.",
            "technologies": ["Python", "Flask", "PyTorch", "Qdrant", "Docker", "Redis", "PostgreSQL", "flask"],
            "live_url": "https://vision-rag.onrender.com",
            "docs_url": "javascript:alert(1)",
            "demo_url": "https://github.com/ShubhamAIML/vision-rag",
            "image_alt": "VisionRAG Multimodal Assistant dashboard preview",
            "problem_statement": "Standard text-only RAG pipelines miss charts and tables inside PDFs.",
            "objective": "Index both OCR/text chunks and visual embeddings for unified retrieval.",
            "contribution": "Designed and implemented the ingestion worker, vector index, and Flask frontend.",
            "architecture_overview": "PDF parser -> Dual Encoder -> Qdrant -> Reranker -> Response Generator.",
            "dataset_info": "Tested on technical financial and research PDFs.",
            "algorithms_models": "Vision-Language Encoder + Dense Retrieval",
            "evaluation_metrics": "",
            "challenges": "Handling multi-column layouts cleanly.",
            "solutions": "Used layout-aware region cropping before embedding.",
            "key_learnings": "Hybrid retrieval significantly reduces hallucinations.",
            "future_improvements": "Add streaming citations overlay.",
        }
        return _FakeResp(
            200,
            {"candidates": [{"content": {"parts": [{"text": json_mod.dumps(structured)}]}}]},
        )

    monkeypatch.setattr(req_mod, "get", _fake_get)
    monkeypatch.setattr(req_mod, "post", _fake_post)

    # Render checks on both Create and Edit project forms + Settings page
    new_html = client.get("/admin/projects/new").get_data(as_text=True)
    assert '<details class="collapsible-section ai-fill-card" id="aiFillCard">' in new_html
    assert 'id="aiFillBtn"' in new_html
    assert 'id="aiGithubUrl"' in new_html
    assert "Manual fields stay untouched" in new_html

    _seed_sample_test_records(client, csrf)
    edit_html = client.get("/admin/projects/1/edit").get_data(as_text=True)
    assert 'id="aiFillBtn"' in edit_html
    assert 'id="inlineAiFillBtn"' not in edit_html

    settings_html = client.get("/admin/settings").get_data(as_text=True)
    assert 'id="testGeminiBtn"' in settings_html

    test_gemini = client.post("/admin/api/gemini/test", headers={"X-CSRF-Token": csrf}, json={})
    assert test_gemini.status_code == 200
    assert "Connected to Gemini API" in test_gemini.get_json()["message"]

    ai_resp = client.post(
        "/admin/api/projects/ai-fill",
        headers={"X-CSRF-Token": csrf},
        json={
            "github_url": "https://github.com/ShubhamAIML/vision-rag.git",
            "extra_notes": "Highlight Qdrant vector search",
        },
    )
    assert ai_resp.status_code == 200
    body = ai_resp.get_json()
    assert body["status"] == "success"
    assert body["meta"]["repo_full_name"] == "ShubhamAIML/vision-rag"
    assert body["meta"]["files_inspected"] == 3
    assert gemini_captured["headers"]["x-goog-api-key"] == "test-gemini-key"
    assert "Highlight Qdrant vector search" in gemini_captured["payload"]["contents"][0]["parts"][0]["text"]

    fields = body["fields"]
    assert fields["title"] == "VisionRAG Multimodal Assistant"
    assert fields["category"] == "generative-ai"
    assert fields["categories"] == ["generative-ai", "computer-vision"]
    assert fields["technologies"] == ["Python", "Flask", "PyTorch", "Qdrant", "Docker"]
    assert len(fields["technologies"]) <= 5
    assert fields["github_url"] == "https://github.com/ShubhamAIML/vision-rag"
    assert fields["live_url"] == "https://vision-rag.onrender.com"
    assert fields["docs_url"] == ""
    assert fields["demo_url"] == ""
    assert "thumbnail_url" not in fields
    assert "screenshots" not in fields
    assert "video_url" not in fields
    assert "shorts_url" not in fields

    # Missing GEMINI_API_KEY error behavior
    app.extensions["gemini_project_service"]._configured_api_key = ""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    missing_key_resp = client.post(
        "/admin/api/projects/ai-fill",
        headers={"X-CSRF-Token": csrf},
        json={"github_url": "https://github.com/ShubhamAIML/vision-rag"},
    )
    assert missing_key_resp.status_code == 400
    assert "GEMINI_API_KEY" in missing_key_resp.get_json()["message"]

    # Automatic fallback cascade on ReadTimeout and 503
    app.extensions["gemini_project_service"]._configured_api_key = "test-gemini-key"
    app.extensions["gemini_project_service"]._configured_model = "gemini-3.6-flash"
    post_calls = []

    def _fake_post_cascade(url, headers=None, json=None, timeout=20):
        post_calls.append(url)
        if "gemini-3.6-flash:" in url:
            raise req_mod.ReadTimeout("Simulated 3.6 timeout")
        if "gemini-3-flash-preview:" in url:
            return _FakeResp(503, {"error": {"code": 503, "message": "High demand"}})
        return _fake_post(url, headers=headers, json=json, timeout=timeout)

    monkeypatch.setattr(req_mod, "post", _fake_post_cascade)
    cascade_resp = client.post(
        "/admin/api/projects/ai-fill",
        headers={"X-CSRF-Token": csrf},
        json={"github_url": "https://github.com/ShubhamAIML/vision-rag"},
    )
    assert cascade_resp.status_code == 200
    cascade_data = cascade_resp.get_json()
    assert cascade_data["meta"]["model_used"] == "gemini-3.5-flash-lite"
    assert cascade_data["meta"]["fallback_used"] is True
    assert cascade_data["meta"]["attempted_models"] == [
        "gemini-3.6-flash",
        "gemini-3-flash-preview",
        "gemini-3.5-flash-lite",
    ]


def test_new_project_defaults_to_first_order_and_shifts_existing(app_ctx):
    app, _ = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/projects/new").get_data(as_text=True))

    # Create project A (defaults to sort_order=1)
    r1 = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "First Added Project",
            "short_description": "First summary.",
            "category": "machine-learning",
            "status": "published",
        },
    )
    assert r1.status_code == 201
    p1 = r1.get_json()["project"]
    assert p1["sort_order"] == 1

    # Create project B (defaults to sort_order=1, pushing A to 2)
    r2 = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Second Added Project",
            "short_description": "Second summary.",
            "category": "machine-learning",
            "status": "published",
        },
    )
    assert r2.status_code == 201
    p2 = r2.get_json()["project"]
    assert p2["sort_order"] == 1

    # Create project C with explicit sort_order=1 (like /admin/projects/new form default), pushing B -> 2 and A -> 3
    r3 = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Third Added Project",
            "short_description": "Third summary.",
            "category": "machine-learning",
            "status": "published",
            "sort_order": 1,
        },
    )
    assert r3.status_code == 201
    public_projects = client.get("/api/projects").get_json()["projects"]
    assert [(p["title"], p["sort_order"]) for p in public_projects] == [
        ("Third Added Project", 1),
        ("Second Added Project", 2),
        ("First Added Project", 3),
    ]

    # Manual override: insert project D at custom sort_order=5 (no collision -> stays 5)
    r4 = client.post(
        "/admin/api/projects",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Manual Order Project",
            "short_description": "Custom order.",
            "category": "web-app",
            "status": "published",
            "sort_order": 5,
        },
    )
    assert r4.status_code == 201
    assert r4.get_json()["project"]["sort_order"] == 5

    # Manual reorder / edit still works as before
    reorder_resp = client.post(
        "/admin/api/projects/reorder",
        headers={"X-CSRF-Token": csrf},
        json={"ordered_ids": [p1["id"], p2["id"], r3.get_json()["project"]["id"], r4.get_json()["project"]["id"]]},
    )
    assert reorder_resp.status_code == 200
    reordered = client.get("/api/projects").get_json()["projects"]
    assert reordered[0]["title"] == "First Added Project"

    # New project HTML form defaults projSortOrder input to value="1"
    new_form_html = client.get("/admin/projects/new").get_data(as_text=True)
    assert 'id="projSortOrder" class="form-input" value="1"' in new_form_html


def test_ai_fill_never_returns_html_500_and_contact_saves_when_smtp_times_out(app_ctx, monkeypatch):
    import requests as req_mod  # pyrefly: ignore[untyped-import]
    import smtplib

    app, fake_sheets = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/projects/new").get_data(as_text=True))

    # Unexpected runtime exception inside GeminiProjectService returns JSON error (not HTML 500)
    monkeypatch.setattr(
        app.extensions["gemini_project_service"],
        "analyze_github_repo",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("Simulated unexpected bug")),
    )
    err_resp = client.post(
        "/admin/api/projects/ai-fill",
        headers={"X-CSRF-Token": csrf},
        json={"github_url": "https://github.com/ShubhamAIML/Portfolio"},
    )
    assert err_resp.status_code == 502
    assert err_resp.get_json()["status"] == "error"
    assert "AI analysis failed" in err_resp.get_json()["message"]

    # When SMTP times out (like Render Free Tier blocking port 587), /contact STILL saves Service Request to Google Sheets
    app.config["TESTING"] = False
    app.config["MAIL_SUPPRESS_SEND"] = False
    app.config["MAIL_USERNAME"] = "skshivam771@gmail.com"
    app.config["MAIL_PASSWORD"] = "abcdefghijklmnop"

    class _TimeoutSMTP:
        def __init__(self, *args, **kwargs):
            raise TimeoutError("SMTP port 587 blocked")

    monkeypatch.setattr(smtplib, "SMTP", _TimeoutSMTP)
    contact_resp = client.post(
        "/contact",
        data={
            "name": "Render Visitor",
            "email": "visitor@example.com",
            "service": "AI Consulting",
            "mobileNumber": "+919999999999",
            "message": "Interested in a custom ML app.",
        },
    )
    assert contact_resp.status_code == 200
    c_data = contact_resp.get_json()
    assert c_data["status"] == "success"
    assert c_data["sheet_saved"] is True
    assert c_data["email_sent"] is False
    assert any("Render Visitor" in row for row in fake_sheets.worksheets["Contacts"].rows)

    # HTTPS Email Webhook transport works without SMTP
    webhook_calls = []

    class _OkWebhookResp:
        status_code = 200
        text = "ok"

    def _fake_webhook_post(url, data=None, json=None, headers=None, timeout=12):
        import json as json_mod
        if json is not None:
            parsed_body = json
        elif isinstance(data, (bytes, bytearray)):
            parsed_body = json_mod.loads(data.decode("utf-8"))
        elif isinstance(data, str):
            parsed_body = json_mod.loads(data)
        else:
            parsed_body = {}
        webhook_calls.append((url, parsed_body, headers))
        return _OkWebhookResp()

    monkeypatch.setattr(req_mod, "post", _fake_webhook_post)
    app.config["EMAIL_WEBHOOK_URL"] = "https://script.google.com/macros/s/demo-hook/exec"
    app.config["EMAIL_WEBHOOK_SECRET"] = "top-secret"
    hook_resp = client.post(
        "/contact",
        data={
            "name": "Webhook Visitor",
            "email": "hook@example.com",
            "service": "Web App",
            "mobileNumber": "+918888888888",
            "message": "Testing HTTPS email delivery.",
        },
    )
    assert hook_resp.status_code == 200
    h_data = hook_resp.get_json()
    assert h_data["sheet_saved"] is True
    assert h_data["email_sent"] is True
    assert h_data["message"] == "Thank you for reaching out. I will get back to you soon."
    assert len(webhook_calls) == 2

    admin_mail_payload = webhook_calls[0][1]
    user_mail_payload = webhook_calls[1][1]
    assert admin_mail_payload["secret"] == "top-secret"
    assert admin_mail_payload["subject"] == "New Inquiry: Web App - Webhook Visitor"
    assert "New Service Inquiry Received" in admin_mail_payload["html"]
    assert "Message:" in admin_mail_payload["body"]
    assert user_mail_payload["subject"].startswith("Inquiry Received -")
    assert "Thank You for Getting in Touch" in user_mail_payload["html"]
    assert "Summary of your inquiry:" in user_mail_payload["body"]
    assert "charset=utf-8" in (webhook_calls[0][2] or {}).get("Content-Type", "").lower()

    # Toast has no timer progress bar & project editor includes interactive screenshot organizer
    scripts_js = open(os.path.join(app.static_folder, "js", "scripts.js"), encoding="utf-8").read()
    styles_css = open(os.path.join(app.static_folder, "css", "styles.css"), encoding="utf-8").read()
    assert "toast-progress" not in scripts_js
    assert "toast-progress" not in styles_css

    proj_form_html = client.get("/admin/projects/new").get_data(as_text=True)
    assert 'id="screenshotsOrganizer"' in proj_form_html
    assert "renderScreenshotsOrganizer" in proj_form_html


def test_ssr_instant_projects_gzip_and_no_navigation_delay(app_ctx):
    app, _ = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))
    _seed_sample_test_records(client, csrf)

    # /projects and / render project cards directly in SSR HTML when cache is warm (no skeleton waterfall)
    projects_resp = client.get("/projects")
    assert projects_resp.status_code == 200
    projects_html = projects_resp.get_data(as_text=True)
    assert 'data-ssr-projects="true"' in projects_html
    assert "Alpha Vision" in projects_html
    assert "Beta Classifier" in projects_html
    assert "pub-skeleton-card" not in projects_html
    assert 'particles.min.js" defer>' in projects_html

    home_html = client.get("/").get_data(as_text=True)
    assert 'data-ssr-projects="true"' in home_html
    assert "Alpha Vision" in home_html
    home_proj_block = home_html.split('id="main-projects-grid"', 1)[1].split('id="ongoing-projects"', 1)[0]
    assert "pub-skeleton-card" not in home_proj_block

    # Gzip compression works when client sends Accept-Encoding: gzip
    gz_resp = client.get("/static/css/styles.css?v=1", headers={"Accept-Encoding": "gzip"})
    assert gz_resp.status_code == 200
    assert gz_resp.headers.get("Content-Encoding") == "gzip"
    assert "immutable" in (gz_resp.headers.get("Cache-Control") or "")

    # Verify artificial 300ms transition delay & bfcache reload were removed
    assert "window.location.reload()" not in open(os.path.join(app.static_folder, "js", "scripts.js"), encoding="utf-8").read()


def test_ai_reels_cms_inspect_and_public_portfolio(app_ctx, monkeypatch):
    import requests as req_mod
    from models.schemas import parse_instagram_reel

    parsed = parse_instagram_reel("https://www.instagram.com/reel/Cx9AiEducat/?igsh=abc")
    assert parsed is not None
    assert parsed["shortcode"] == "Cx9AiEducat"
    assert parsed["embed_url"] == "https://www.instagram.com/reel/Cx9AiEducat/embed/"

    parsed_user_reel = parse_instagram_reel("https://www.instagram.com/shubham.kumar.shiv/reel/DhPCbsRzYys/")
    assert parsed_user_reel is not None
    assert parsed_user_reel["shortcode"] == "DhPCbsRzYys"
    assert parsed_user_reel["canonical_url"] == "https://www.instagram.com/reel/DhPCbsRzYys/"
    assert parsed_user_reel["embed_url"] == "https://www.instagram.com/reel/DhPCbsRzYys/embed/"

    parsed_user_post = parse_instagram_reel("instagram.com/shubham.kumar.shiv/p/AbCdEf123/?igsh=xyz")
    assert parsed_user_post is not None
    assert parsed_user_post["shortcode"] == "AbCdEf123"
    assert parsed_user_post["canonical_url"] == "https://www.instagram.com/p/AbCdEf123/"

    assert parse_instagram_reel("https://www.instagram.com/reels/audio/12345678/") is None
    assert parse_instagram_reel("https://youtube.com/shorts/abc123") is None

    app, fake_sheets = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))

    class _FakeIGResp:
        def __init__(self, status_code=200, text="", content=b"", headers=None):
            self.status_code = status_code
            self.ok = 200 <= status_code < 300
            self.text = text
            self.content = content
            self.headers = headers or {}

    def _fake_get(url, headers=None, timeout=6, allow_redirects=True):
        if "youtube.com/oembed" in url:
            return _FakeIGResp(
                200,
                text='{"title":"AI Attention Explained on Shorts","author_name":"Shubham","thumbnail_url":"https://i.ytimg.com/vi/YtAiShort99/hqdefault.jpg"}',
            )
        if "instagram.com/reel/Cx9AiEducat" in url or "instagram.com/reel/DhPCbsRzYys" in url or "shubham.kumar.shiv/reel/DhPCbsRzYys" in url:
            html_doc = (
                '<html><head>'
                '<meta property="og:image" content="https://scontent.cdninstagram.com/v/cover.jpg" />'
                '<meta property="og:video:secure_url" content="https://scontent.cdninstagram.com/v/reel.mp4" />'
                '<meta property="og:title" content="Attention Mechanism Explained" />'
                '</head><body></body></html>'
            )
            return _FakeIGResp(200, text=html_doc)
        if url == "https://scontent.cdninstagram.com/v/cover.jpg":
            return _FakeIGResp(200, content=b"\xff\xd8\xff\xe0fake-jpeg-bytes", headers={"Content-Type": "image/jpeg"})
        return _FakeIGResp(404)

    monkeypatch.setattr(req_mod, "get", _fake_get)

    inspect_resp = client.post(
        "/admin/api/reels/inspect",
        headers={"X-CSRF-Token": csrf},
        json={"url": "https://www.instagram.com/Cx9AiEducat/".replace("/Cx9AiEducat/", "/reel/Cx9AiEducat/")},
    )
    assert inspect_resp.status_code == 200
    ins = inspect_resp.get_json()
    assert ins["thumbnail_url"] == "https://scontent.cdninstagram.com/v/cover.jpg"
    assert ins["video_url"] == "https://scontent.cdninstagram.com/v/reel.mp4"

    inspect_user_resp = client.post(
        "/admin/api/reels/inspect",
        headers={"X-CSRF-Token": csrf},
        json={"url": "https://www.instagram.com/shubham.kumar.shiv/reel/DhPCbsRzYys/"},
    )
    assert inspect_user_resp.status_code == 200
    assert inspect_user_resp.get_json()["shortcode"] == "DhPCbsRzYys"

    # YouTube Shorts fetch in AI Reels inspector & oEmbed auto-fill
    _orig_fake_get = _fake_get

    def _fake_get_with_yt(url, params=None, headers=None, timeout=6, allow_redirects=True):
        if "youtube.com/oembed" in url:
            class _FakeOEmbed:
                ok = True
                status_code = 200

                def json(self):
                    return {
                        "title": "AI Attention Explained on Shorts",
                        "author_name": "Shubham",
                        "thumbnail_url": "https://i.ytimg.com/vi/YtAiShort99/hqdefault.jpg",
                    }

            return _FakeOEmbed()
        return _orig_fake_get(url, headers=headers, timeout=timeout, allow_redirects=allow_redirects)

    monkeypatch.setattr(req_mod, "get", _fake_get_with_yt)
    inspect_yt = client.post(
        "/admin/api/reels/inspect",
        headers={"X-CSRF-Token": csrf},
        json={"url": "https://www.youtube.com/shorts/YtAiShort99"},
    )
    assert inspect_yt.status_code == 200
    yt_meta = inspect_yt.get_json()
    assert yt_meta["provider"] == "youtube"
    assert yt_meta["youtube_video_id"] == "YtAiShort99"
    assert yt_meta["title"] == "AI Attention Explained on Shorts"
    assert yt_meta["thumbnail_url"] == "https://i.ytimg.com/vi/YtAiShort99/hqdefault.jpg"

    yt_reel = client.post(
        "/admin/api/reels",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": yt_meta["title"],
            "topic": "YouTube Shorts",
            "instagram_url": yt_meta["instagram_url"],
            "thumbnail_url": yt_meta["thumbnail_url"],
            "status": "published",
        },
    )
    assert yt_reel.status_code == 201
    yt_item = yt_reel.get_json()["item"]
    assert yt_item["provider"] == "youtube"
    assert yt_item["youtube_video_id"] == "YtAiShort99"

    # Duplicate reel (even via watch?v=... instead of /shorts/) is rejected cleanly
    dup_yt = client.post(
        "/admin/api/reels",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Duplicate Attempt",
            "instagram_url": "https://www.youtube.com/watch?v=YtAiShort99",
            "status": "published",
        },
    )
    assert dup_yt.status_code == 400
    assert "already uploaded" in dup_yt.get_json()["message"].lower()

    dup_inspect = client.post(
        "/admin/api/reels/inspect",
        headers={"X-CSRF-Token": csrf},
        json={"url": "https://youtu.be/YtAiShort99"},
    )
    assert dup_inspect.status_code == 200
    assert dup_inspect.get_json()["already_uploaded"] is True

    # Save published AI Reel + one draft Reel
    pub_reel = client.post(
        "/admin/api/reels",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Transformers in 60 Seconds",
            "topic": "LLMs",
            "instagram_url": ins["instagram_url"],
            "thumbnail_url": ins["thumbnail_url"],
            "video_url": ins["video_url"],
            "status": "published",
        },
    )
    assert pub_reel.status_code == 201
    reel_id = pub_reel.get_json()["item"]["id"]

    draft_reel = client.post(
        "/admin/api/reels",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Hidden Draft Reel",
            "instagram_url": "https://www.instagram.com/reel/DraftOnly12/",
            "status": "draft",
        },
    )
    assert draft_reel.status_code == 201

    # Verify /admin/reels and redesigned dashboard include motion, sortable drag-reorder & AI reels
    reels_admin = client.get("/admin/reels")
    assert reels_admin.status_code == 200
    reels_admin_html = reels_admin.get_data(as_text=True)
    assert "Transformers in 60 Seconds" in reels_admin_html
    assert "initSortableBoard" in reels_admin_html
    assert "initSmoothReorder" not in reels_admin_html
    assert "resetReelForm" in reels_admin_html

    dash_html = client.get("/admin/dashboard").get_data(as_text=True)
    assert "animateStatValue" in dash_html
    assert 'id="dashReelsSection"' in dash_html
    assert 'id="dashContentSection"' in dash_html
    assert 'href="/admin/reels"' in dash_html
    assert 'href="/admin/content"' in dash_html

    admin_css = open(os.path.join(app.static_folder, "css", "admin.css"), encoding="utf-8").read()
    assert ".admin-content > .panel-card.dash-anim-in" in admin_css
    assert ".recent-proj-item.is-floating" in admin_css
    assert "dashReelsBoard" in dash_html

    # Also save an embed-only reel (no thumbnail/mp4) -> public homepage must render live Instagram iframe directly
    embed_only = client.post(
        "/admin/api/reels",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Embed Only Reel",
            "instagram_url": "https://www.instagram.com/reel/EmbedLive99/",
            "status": "published",
        },
    )
    assert embed_only.status_code == 201

    # Drag reorder endpoint updates order cleanly
    reorder_resp = client.post(
        "/admin/api/reels/reorder",
        headers={"X-CSRF-Token": csrf},
        json={"ordered_ids": [yt_item["id"], reel_id]},
    )
    assert reorder_resp.status_code == 200
    assert client.get("/api/portfolio").get_json()["reels"][0]["id"] == yt_item["id"]

    # Homepage keeps only All Reels nav link (no homepage reels section); /reels page serves published reels cleanly
    home_html = client.get("/").get_data(as_text=True)
    assert 'id="ai-reels"' not in home_html
    assert 'href="/reels"' in home_html
    assert "Hidden Draft Reel" not in home_html

    # Dedicated /reels page renders all published reels, pure play area, pause-only title overlay, custom volume slider, and topic filters
    all_reels_resp = client.get("/reels")
    assert all_reels_resp.status_code == 200
    all_reels_html = all_reels_resp.get_data(as_text=True)
    assert "All <span>AI Bytes</span>" in all_reels_html
    assert 'id="all-reels-grid"' in all_reels_html
    assert 'data-reel-topic="all"' in all_reels_html
    assert "ai-reel-title-overlay" in all_reels_html
    assert "ai-reel-vol-slider" in all_reels_html
    assert 'data-reel-yt-player data-video-id="YtAiShort99"' in all_reels_html
    assert "https://www.instagram.com/reel/EmbedLive99/embed/" in all_reels_html
    assert "Transformers in 60 Seconds" in all_reels_html
    assert "AI Attention Explained on Shorts" in all_reels_html
    assert "Hidden Draft Reel" not in all_reels_html

    # Proxy serves verified published thumbnail and rejects draft/missing ID
    thumb_ok = client.get(f"/media/reel-thumb/{reel_id}")
    assert thumb_ok.status_code == 200
    assert thumb_ok.data == b"\xff\xd8\xff\xe0fake-jpeg-bytes"
    assert client.get(f"/media/reel-thumb/{draft_reel.get_json()['item']['id']}").status_code == 404


def test_dashboard_html_content_upload_and_share_link(app_ctx, monkeypatch):
    import io
    import requests as req_mod

    app, fake_sheets = app_ctx
    client = app.test_client()
    _login_admin(client)
    csrf = _extract_csrf(client.get("/admin/dashboard").get_data(as_text=True))

    # Non-HTML file is rejected
    bad_resp = client.post(
        "/admin/api/content-pages/upload",
        headers={"X-CSRF-Token": csrf},
        data={"html_file": (io.BytesIO(b"plain text"), "notes.txt"), "title": "Bad"},
        content_type="multipart/form-data",
    )
    assert bad_resp.status_code == 400

    # Valid HTML upload creates shareable link accessible without login
    sample_html = b"<!doctype html><html><body><h1>RAG Study Notes</h1><p>Private shared link.</p></body></html>"
    up_resp = client.post(
        "/admin/api/content-pages/upload",
        headers={"X-CSRF-Token": csrf},
        data={
            "html_file": (io.BytesIO(sample_html), "rag-notes.html"),
            "title": "RAG Study Notes",
            "slug": "rag-study-notes",
        },
        content_type="multipart/form-data",
    )
    assert up_resp.status_code == 201
    item = up_resp.get_json()["item"]
    assert item["share_path"] == "/content/rag-study-notes"

    # Public portfolio homepage & /api/portfolio must NEVER expose dashboard content pages
    assert "RAG Study Notes" not in client.get("/").get_data(as_text=True)
    portfolio_json = client.get("/api/portfolio").get_json()
    assert "content_pages" not in portfolio_json

    # Shared link renders the uploaded HTML cleanly for external visitors
    anon_client = app.test_client()
    shared_page = anon_client.get("/content/rag-study-notes")
    assert shared_page.status_code == 200
    assert "text/html" in (shared_page.content_type or "")
    assert "<h1>RAG Study Notes</h1>" in shared_page.get_data(as_text=True)

    # Favicon assets & routes serve the custom ShubCodeX logo (never Render default icon)
    ico_resp = anon_client.get("/favicon.ico")
    assert ico_resp.status_code == 200
    assert "image/" in (ico_resp.content_type or "")
    assert len(ico_resp.data) > 100

    svg_resp = anon_client.get("/static/images/favicon.svg")
    assert svg_resp.status_code == 200
    assert "svg" in (svg_resp.content_type or "")

    for route in ("/", "/projects", "/reels", "/admin"):
        page_html = anon_client.get(route).get_data(as_text=True)
        assert "favicon.svg" in page_html
        assert "apple-touch-icon.png" in page_html

    # Google Drive link hosting works & renders HTML on /content/<slug>
    drive_resp = client.post(
        "/admin/api/content-pages/upload",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Drive AI Notes",
            "slug": "drive-ai-notes",
            "external_url": "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz12345/view?usp=sharing",
        },
    )
    assert drive_resp.status_code == 201
    drive_item = drive_resp.get_json()["item"]
    assert drive_item["storage_provider"] == "gdrive"
    assert drive_item["storage_url"] == "https://drive.google.com/uc?export=download&id=1AbCdEfGhIjKlMnOpQrStUvWxYz12345"

    class _FakeDriveResp:
        ok = True
        url = "https://drive.usercontent.google.com/download"
        text = "<!doctype html><html><body><h2>Hosted via Google Drive</h2></body></html>"

    monkeypatch.setattr(req_mod, "get", lambda *a, **kw: _FakeDriveResp())
    drive_page = anon_client.get("/content/drive-ai-notes")
    assert drive_page.status_code == 200
    assert "<h2>Hosted via Google Drive</h2>" in drive_page.get_data(as_text=True)

    # Cloudinary mode uploads raw HTML bytes cleanly when configured
    img_svc = app.extensions["image_service"]
    monkeypatch.setattr(img_svc, "cloud_name", "demo-cloud")
    monkeypatch.setattr(img_svc, "api_key", "key123")
    monkeypatch.setattr(img_svc, "api_secret", "sec123")
    monkeypatch.setattr(
        img_svc,
        "upload_raw_bytes",
        lambda data, filename, mimetype="text/html", folder="": "https://res.cloudinary.com/demo-cloud/raw/upload/v1/cloud-page.html",
    )
    cloud_resp = client.post(
        "/admin/api/content-pages/upload",
        headers={"X-CSRF-Token": csrf},
        data={
            "html_file": (io.BytesIO(b"<html><body>Cloud</body></html>"), "cloud-page.html"),
            "title": "Cloud Page",
            "slug": "cloud-page",
            "storage_mode": "cloudinary",
        },
        content_type="multipart/form-data",
    )
    assert cloud_resp.status_code == 201
    cloud_item = cloud_resp.get_json()["item"]
    assert cloud_item["storage_provider"] == "cloudinary"
    assert cloud_item["storage_url"].startswith("https://res.cloudinary.com/demo-cloud/raw/upload/")

    # Dedicated /admin/content page & sidebar nav work cleanly
    assert app.test_client().get("/admin/content").status_code == 302
    content_admin = client.get("/admin/content")
    assert content_admin.status_code == 200
    content_admin_html = content_admin.get_data(as_text=True)
    assert "RAG Study Notes" in content_admin_html
    assert "/content/rag-study-notes" in content_admin_html

    # Deleting removes share access
    del_resp = client.delete(f"/admin/api/content-pages/{item['id']}", headers={"X-CSRF-Token": csrf})
    assert del_resp.status_code == 200
    assert anon_client.get("/content/rag-study-notes").status_code == 404
