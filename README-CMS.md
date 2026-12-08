# ShubCodeX Portfolio — Complete CMS & Deployment Documentation

A modular, production-ready **Flask + Google Sheets + Cloudinary** Portfolio CMS built for the **ShubCodeX** portfolio. All live portfolio data, analytics, and contact inquiries are stored in a single Google Spreadsheet, while images and Resume PDFs support both **Cloudinary** drag-and-drop uploads and **Google Drive** shareable links.

---

## 1. Architecture Overview

```text
Portfolio/
├── app.py                              # App factory, security headers, background CMS pre-warm, Gunicorn entrypoint
├── config.py                           # Environment-driven configuration & .env loader
├── Procfile                            # Gunicorn 1-worker multi-thread process command
├── render.yaml                         # Render deployment Blueprint (/api/health + env vars)
├── requirements.txt                    # Python dependencies (Flask, Gunicorn, gspread, google-auth, Flask-Mail, requests)
├── .env.example                        # Environment variable template (copy to .env locally)
├── README.md                           # Main repository overview & quick-start guide
├── README-CMS.md                       # Complete setup, Cloudinary, Google Sheets, Security & Render guide
│
├── models/
│   └── schemas.py                      # Input validation, Google Drive URL normalization, worksheet headers
│
├── services/
│   ├── analytics_service.py            # Daily visitor tracking stats & customer service requests manager
│   ├── auth_service.py                 # Werkzeug password hashing, session auth, CSRF protection, login throttling
│   ├── base_cms_service.py             # Reusable repository abstraction over Google Sheets + CacheService
│   ├── cache_service.py                # Thread-safe TTL cache + public-only JSON fallback snapshot
│   ├── default_seed.py                 # Minimal empty schema defaults for unconfigured fallback
│   ├── education_service.py            # Education CRUD & public sorting
│   ├── email_service.py                # Gmail SMTP notifications, placeholder validation, test emails
│   ├── experience_service.py           # Work experience CRUD & public sorting
│   ├── gemini_project_service.py       # GitHub analyzer & Gemini AI structured auto-fill with multi-model fallback
│   ├── google_sheets.py                # Thread-safe GoogleSheetsClient (google-auth + gspread)
│   ├── image_service.py                # Cloudinary image/PDF uploads (f_auto,q_auto) + local fallback & connection check
│   ├── ongoing_projects_service.py     # Ongoing research/dev projects CRUD + promote-to-Projects draft workflow
│   ├── profile_service.py              # Profile & social links management
│   ├── project_service.py              # Full Project CRUD, pinned sorting, status filtering, public projection
│   ├── services_cms_service.py         # Freelance/consulting services CRUD
│   ├── settings_service.py             # Non-secret site configuration & maintenance mode toggle
│   └── skills_service.py               # Technical skills CRUD, reordering, category grouping
│
├── routes/
│   ├── public.py                       # /, /projects, /contact, /send-daily-summary
│   ├── api.py                          # GET /api/projects, /api/projects/<slug>, /api/portfolio, /api/health
│   └── admin.py                        # /admin login, dashboard, CMS pages, upload APIs & protected /admin/api/*
│
├── templates/
│   ├── index.html                      # Public portfolio (Hero, About, Resume, Projects, Ongoing, Services, Contact)
│   ├── projects.html                   # All published projects directory with live category filters & search
│   ├── project_detail.html             # Dedicated case-study page, 16:9 screenshot carousel & custom YouTube player
│   ├── maintenance.html                # Optional maintenance mode page
│   └── admin/
│       ├── base_admin.html             # Admin layout, upload modal + media picker + in-browser converter & zoom inspector
│       ├── login.html                  # Secure admin login page
│       ├── dashboard.html              # Overview, visitor trend chart, recent inquiries, quick actions
│       ├── projects.html               # Projects manager with drag-and-drop ordering, pinning, status badges
│       ├── project_form.html           # Project editor with live site-card preview & Cloudinary uploads
│       ├── project_preview.html        # Full project case-study preview
│       ├── ongoing.html                # Ongoing projects tracker & "Promote to Draft" action
│       ├── profile.html                # Profile editor with live Hero preview, photo & Resume PDF uploads
│       ├── media.html                  # Cloudinary Media Library (100+ pagination, Replace, Compress, Direct Apply, Delete)
│       ├── skills.html                 # Skills CRUD & drag-and-drop ordering
│       ├── experience.html             # Work experience CRUD
│       ├── education.html              # Education history CRUD
│       ├── services.html               # Services & pricing CRUD
│       ├── requests.html               # Customer service requests / contact leads inbox
│       └── settings.html               # Site config, Sheets/Cache controls, Email test, Cloudinary test, Password hash
│
├── static/
│   ├── css/
│   │   ├── styles.css                  # Public portfolio styles (dark/light theme, responsive grid, toast notifications)
│   │   └── admin.css                   # Admin CMS glassmorphic UI, modals, drag-and-drop upload zone
│   └── js/
│       ├── scripts.js                  # Progressive /api/portfolio hydration, project loading, carousel & custom YT player
│       ├── projectsData.js             # Public project cards, category filters, and case-study link navigation
│       └── admin.js                    # CSRF adminFetch, upload/library modal, WebP/JPG/PNG converter & 800% touch zoom
│
└── tests/
    └── test_cms.py                     # Automated pytest suite (21 tests)
```

---

## 2. Key Features & Performance Architecture

- **Single-Spreadsheet Google Sheets CMS:** Stores all 10 data tabs (`Projects`, `OngoingProjects`, `Profile`, `Skills`, `Experience`, `Education`, `Services`, `Settings`, `Visitors`, `Contacts`) inside one spreadsheet.
- **Single-Call Batch Loading + Stale-While-Revalidate:**
  - Startup pre-warm (`warm_cms_batch`), `/api/portfolio`, and **Refresh Cache** use `GoogleSheetsClient.get_batch_records()` (`values_batch_get`) to fetch all cold CMS tabs in **1 HTTP API call**.
  - Default `CMS_CACHE_TTL=900` (15 minutes) + instant `instance/public_cache.json` snapshot fallback and `trigger_background_warm()` keep public pages (`/`, `/projects`, `/projects/<slug>`) fast without blocking visitors.
- **Unified Upload Studio (Media Picker + On-Demand Converter + 800% Touch Zoom):** Every admin upload button (Profile Photo, Resume PDF, Project Thumbnail, Additional Screenshots) opens one dialog with both **Upload New** and **Media Library** picker tabs, plus an on-demand **Convert / Compress** studio (`WebP`, `JPEG`, `PNG`, quality/width controls, multi-image support, and `100%–800%` desktop + pinch-to-zoom inspection).
- **Cloudinary Media Manager (`/admin/media`):** Supports **100+ `next_cursor` pagination**, **Copy Link**, **Replace** in-place, **Compress** (convert & overwrite uploaded images), **Direct Update** to Profile/Project, and permanent deletion.
- **Gemini AI Project Auto-Fill (`/admin/projects/new` & `/edit`):** Collapsible **Fill with AI (GitHub → Gemini)** dropdown (`gemini-3.6-flash` primary with automatic multi-model fallback on timeout/404/429/503). Inspects repository metadata, language breakdown, file tree, `README`, dependencies, and key code files, then populates project details, **top 5 best technologies**, and case-study sections while keeping manual fields (**Thumbnail**, **Screenshots**, **YouTube Video**, **YouTube Shorts**, **Status**, **Pin/Featured**, **Sort Order**) untouched.
- **Newest-First Project Ordering (`sort_order = 1` Default):** Newly added or promoted projects default to order `1` and automatically shift existing projects (`>= requested_order`) down by `+1` while still allowing manual order entry and drag-and-drop reordering.

---

## 3. Google Sheets CMS Setup

1. Create a Google Spreadsheet and copy its ID from the URL:
   `https://docs.google.com/spreadsheets/d/<PROJECTS_SHEET_ID>/edit`
2. In **Google Cloud Console**, enable **Google Sheets API** and **Google Drive API**, create a **Service Account**, and download its JSON key.
3. Share the Google Spreadsheet with the service account's `client_email` as **Editor**.
4. Set environment variables in `.env`:
   - `PROJECTS_SHEET_ID=<your-spreadsheet-id>`
   - `PROJECTS_WORKSHEET=Projects`
   - `VISITORS_WORKSHEET=Visitors`
   - `CONTACTS_WORKSHEET=Contacts`
   - `GOOGLE_SERVICE_ACCOUNT_JSON=` *(raw JSON string, base64-encoded JSON, or path such as `creds.json`)*
5. Sign in at `/admin` -> **Settings** (or **Dashboard**) and click **Seed Empty Sheets**.
   This ensures all **10 worksheets** exist in your spreadsheet:
   - `Projects`
   - `OngoingProjects`
   - `Profile`
   - `Skills`
   - `Experience`
   - `Education`
   - `Services`
   - `Settings`
   - `Visitors`
   - `Contacts`

---

## 4. Media & Resume Hosting (Cloudinary + Google Drive)

Because Render's local filesystem is ephemeral across deploys/restarts, production media should live on **Cloudinary** or **Google Drive** (both work side by side):

### Option A: Cloudinary (Recommended for Direct Dashboard Uploads)
1. Create a free account at [cloudinary.com](https://cloudinary.com) (25 monthly credits pool; 10 MB per image/raw file on Cloudinary, 5 MB default app upload cap via `MAX_UPLOAD_BYTES`).
2. Copy **Cloud Name**, **API Key**, and **API Secret** from **Cloudinary Console -> Settings -> API Keys** (`/settings/api-keys`).
3. Add them to `.env` (and Render Environment Variables):
   ```env
   CLOUDINARY_CLOUD_NAME=your_cloud_name
   CLOUDINARY_API_KEY=your_api_key
   CLOUDINARY_API_SECRET=your_api_secret
   ```
4. **Enable PDF Resume delivery:** Go to **Cloudinary Console -> Settings -> Security** (`/settings/security`), check **Allow delivery of PDF and ZIP files**, and click **Save**.
5. Restart the app, open `/admin/settings`, and click **Test Cloudinary** to verify connectivity.
   - Uploaded images are automatically served with `f_auto,q_auto` (automatic WebP/AVIF conversion & compression).
   - Resume PDFs upload as `raw` assets to `shubcodex_portfolio/files`.

### Option B: Google Drive Shareable Links (Always Supported)
- Any image field (Profile Photo, Project Thumbnail, Additional Screenshots) accepts Google Drive share links (`Anyone with the link -> Viewer`) and automatically converts them via `normalize_image_url()`.
- The **Resume PDF URL** field accepts Google Drive PDF share links and converts them to direct download URLs via `normalize_file_url()`.

---

## 5. Email Setup (Contact Form & Daily Summary)

Configure Gmail SMTP variables in `.env` / Render:
```env
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=True
MAIL_USER=your-gmail@gmail.com
MAIL_PASS=your-16-char-gmail-app-password
```
- Generate a Gmail **App Password** for local/paid-server SMTP (`MAIL_TIMEOUT=8` prevents hanging).
- **Important for Render Free Tier:** Render blocks outbound SMTP ports `25/465/587` on free web services. Service requests still save to Google Sheets automatically, and to send real emails over **HTTPS port 443** set either:
  - `EMAIL_WEBHOOK_URL` (+ optional `EMAIL_WEBHOOK_SECRET`) pointing to a Google Apps Script Web App connected to your Gmail, OR
  - `RESEND_API_KEY` (+ optional `RESEND_FROM_EMAIL`).
- Test delivery anytime from `/admin/settings` -> **Send Test Email**.
- `GET /send-daily-summary` emails today's visitor and contact inquiry counts to `MAIL_USER` (suitable for cron/uptime ping).

---

## 6. Running Locally (Windows / Linux / macOS)

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your values (`FLASK_SECRET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` or `ADMIN_PASSWORD_HASH`, `PROJECTS_SHEET_ID`, `GOOGLE_SERVICE_ACCOUNT_JSON`, `CLOUDINARY_*`, `MAIL_*`).
3. Start the server:
   ```bash
   python app.py
   ```
4. Open:
   - Public portfolio: `http://localhost:5000/`
   - All Projects: `http://localhost:5000/projects`
   - Admin CMS: `http://localhost:5000/admin`

---

## 7. Security Features

- **Environment-Only Secrets:** Credentials, API keys, and passwords are read strictly from environment variables / `.env` (never committed or stored in Google Sheets).
- **Werkzeug Password Hashing:** Plaintext `ADMIN_PASSWORD` is hashed at startup with `pbkdf2:sha256`, or you can set `ADMIN_PASSWORD_HASH` directly from `/admin/settings`.
- **CSRF Protection:** All admin mutating endpoints (`/admin/api/*`, `/admin/logout`) enforce per-session CSRF token validation (`X-CSRF-Token`) via `hmac.compare_digest`.
- **Session & Header Hardening:** `HttpOnly`, `SameSite=Lax`, production `Secure` cookies, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, and `Cache-Control: no-store` on `/admin/*`.
- **Login Throttling:** Rate-limits repeated failed admin login attempts (`LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCKOUT_SECONDS`).
- **Draft & Archived Privacy:** Public routes and `/api/projects` strictly expose `status == "published"` items; `instance/public_cache.json` never stores drafts, archived entries, or secrets.
- **URL Safety:** Rejects unsafe URI schemes (`javascript:`, `data:`, etc.) on CMS URL inputs.

---

## 8. Render Deployment Configuration

- **Blueprint / Procfile Included:** Ready-to-deploy [render.yaml](render.yaml) and [Procfile](Procfile).
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `gunicorn app:app --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT` *(1 worker + threads keeps the in-memory CMS cache & instant admin updates synchronized across all requests)*
- **Health Check Path:** `/api/health`
- **Recommended Environment Variables:**
  - `FLASK_SECRET_KEY`
  - `ADMIN_EMAIL`
  - `ADMIN_PASSWORD` *(or `ADMIN_PASSWORD_HASH`)*
  - `PROJECTS_SHEET_ID`
  - `PROJECTS_WORKSHEET=Projects`
  - `GOOGLE_SERVICE_ACCOUNT_JSON`
  - `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`
  - `MAIL_USER`, `MAIL_PASS`
  - `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.6-flash`
  - `GITHUB_TOKEN` *(optional — raises GitHub REST API rate limits on shared IPs & reads private repos)*
  - `SESSION_COOKIE_SECURE=True`

---

## 9. Running Tests

```bash
python -m pytest tests/test_cms.py -v
```
