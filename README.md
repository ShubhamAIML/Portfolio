# ShubCodeX Portfolio — Full-Stack Flask + Google Sheets CMS + Cloudinary Media Studio

A modern, production-ready developer portfolio and headless-style CMS powered by **Flask**, **Google Sheets** (single-spreadsheet 10-tab backend), **Cloudinary CDN**, and **Gmail SMTP** — engineered for fast rendering, zero external database cost, and rich media/project storytelling.

---

## Key Highlights

### Public Portfolio Experience
- **Responsive Multi-Section Portfolio (`/`)**: Hero intro with profile photo & Resume CV download, editorial About Me + grouped Technical Skills, Experience & Education timelines, Featured & Pinned Projects grid, Ongoing Research/Dev progress cards, Consulting Services, and Contact Inquiry form.
- **All Projects Directory (`/projects`)**: Live search and category filtering (`Machine Learning`, `Deep Learning`, `NLP`, `Computer Vision`, `Web App`, `IoT / TinyML`, etc.) backed by `/api/projects`.
- **Dedicated Case-Study Pages (`/projects/<slug>`)**:
  - Clean `16:9` auto-sliding screenshot carousel with lightbox viewer (excludes the project thumbnail automatically when uploaded screenshots exist, falling back to the thumbnail only when no screenshots are uploaded).
  - Unified tabbed **Demo Video & Vertical Shorts** custom minimal player (Play/Pause, progress scrubbing, Speed & Quality selector defaulting cleanly up to `1080p`/`Auto`, optional captions toggle, fullscreen) without external platform clutter.
  - Structured editorial **Case Study Breakdown** (Problem Statement, Objective, Contribution, Architecture, Dataset, Algorithms & Models, Evaluation Metrics, Challenges, Solutions, Key Learnings, Future Improvements).
- **Dark / Light Theme + Smooth Scroll**: GPU-friendly card rendering with persistent theme selection (`localStorage`) and interactive particle background.

### Protected Admin CMS (`/admin`)
- **Dashboard Overview (`/admin/dashboard`)**: Project stats, visitor trend chart, recent customer inquiries, Google Sheets connection status, and cache controls.
- **Full Content Management**:
  - **Projects (`/admin/projects`)**: Create/Edit/Preview, Draft/Published/Archived lifecycle, Pinned/Featured flags, newest-first default ordering (`sort_order = 1` automatically shifts older projects down while supporting manual order & drag-and-drop), multi-category assignment, YouTube Video & Shorts links, and 11 optional case-study sections.
  - **Fill with AI (GitHub → Gemini)**: Collapsible AI assistant dropdown inside both New & Edit Project editors (`project_form.html`). Paste any GitHub repository URL (`gemini-3.6-flash` primary with automatic fallback across `gemini-3-flash-preview`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, etc.) to analyze repo metadata, file tree, README, dependencies & entry files and auto-populate title, slug, categories, descriptions, **top 5 best technologies**, and case-study fields — while preserving manual fields (**Thumbnail**, **Screenshots**, **YouTube Video/Shorts**, **Status**, **Pin/Featured**, **Sort Order**).
  - **Ongoing Projects (`/admin/ongoing`)**: Progress tracking bars + one-click **Promote to Projects (Draft)** workflow.
  - **Profile (`/admin/profile`)**, **Skills (`/admin/skills`)**, **Experience (`/admin/experience`)**, **Education (`/admin/education`)**, **Services (`/admin/services`)**, **Service Requests (`/admin/requests`)**, and **Settings (`/admin/settings`)**.
- **Unified Upload Modal + Integrated Media Library Picker**:
  - Every admin upload button (Project Thumbnail, Screenshots, Profile Photo, Resume PDF) opens a single modal with **Upload New** (drag & drop / file browse) and **Media Library** (searchable Cloudinary picker with single/multi-select and cursor pagination).
- **On-Demand In-Browser Image Converter & Zoom Quality Inspector**:
  - Images stay untouched until you click **Convert / Compress** inside the upload popup — then switch cleanly inside the same popup to convert between **WebP (`.webp`)**, **JPEG (`.jpg`)**, and **PNG (`.png`)**, adjust quality (`15%–100%`) and max width (`Original`, `1920px`, `1280px`, `800px`), compare exact **Before → After** byte sizes (`% saved`), inspect multiple images via a thumbnail strip (**Convert Image** or **Convert All**), and zoom up to **800%** (mouse wheel / pan on desktop + 2-finger pinch-zoom, single-finger pan, and double-tap on mobile) with **Converted Preview** vs **Original** comparison and local download.
- **Cloudinary Media Library (`/admin/media`)**:
  - Full asset grid with Photos / PDFs & Docs filtering, live search, **100+ Cloudinary `next_cursor` pagination** (`Prev`, `Next`, and **Load More from Cloudinary**), **Copy Link**, **Replace** in-place (`overwrite=true`, CDN invalidation), **Compress** (loads any already-uploaded image into the Converter + Zoom Inspector and overwrites it in-place), **Direct Update** to Profile/Project, and permanent deletion.

---

## Performance Architecture

- **Single-Request Batch Loading (`values_batch_get`)**: Server pre-warming (`warm_cms_batch`), `/api/portfolio`, and Admin **Refresh Cache** fetch all 8 CMS tabs (`Profile`, `Settings`, `Projects`, `Skills`, `Experience`, `Education`, `Services`, `OngoingProjects`) in **1 single Google Sheets API request** (`GoogleSheetsClient.get_batch_records`), staying well within Google Sheets' 60 reads/min per-user quota.
- **15-Minute In-Memory TTL Cache + Disk Fallback (`CMS_CACHE_TTL=900`)**:
  - Public edits saved through the Admin panel immediately update both RAM cache and `instance/public_cache.json`.
  - If the in-memory cache expires or is cold on boot, public routes (`/`, `/projects`, `/projects/<slug>`, `/api/projects`) serve `instance/public_cache.json` immediately and trigger `trigger_background_warm()` asynchronously.
- **Metadata & Connection Caching**: `open_spreadsheet()` caches spreadsheet handles for `300s` and `test_connection()` caches status checks for `60s` (reset immediately on manual refresh).

---

## Project Structure

```text
Portfolio/
├── app.py                              # Flask app factory, security headers, warm_cms_batch, Gunicorn entrypoint
├── config.py                           # Environment configuration & .env loader
├── Procfile                            # Process command for PaaS hosting
├── render.yaml                         # Render Blueprint (1 worker + threads, /api/health check)
├── requirements.txt                    # Python dependencies
├── .env.example                        # Safe environment variable template
├── README.md                           # Main project overview & guide
├── README-CMS.md                       # Detailed CMS setup & operations reference
│
├── models/
│   └── schemas.py                      # Validation, URL/Drive normalization, YouTube parser, worksheet headers
│
├── services/
│   ├── analytics_service.py            # Visitor views tracking & customer inquiry management
│   ├── auth_service.py                 # Werkzeug pbkdf2:sha256 hashing, session auth, CSRF, login throttling
│   ├── base_cms_service.py             # Reusable Google Sheets + Cache repository base classes
│   ├── cache_service.py                # Thread-safe TTL cache + public-only JSON fallback snapshot
│   ├── default_seed.py                 # Minimal schema defaults when CMS is unconfigured
│   ├── education_service.py            # Education CRUD & sorting
│   ├── email_service.py                # Gmail SMTP delivery, placeholder check & daily summary
│   ├── experience_service.py           # Work experience CRUD & sorting
│   ├── gemini_project_service.py       # GitHub repo analyzer & Gemini structured project auto-fill
│   ├── google_sheets.py                # Thread-safe GoogleSheetsClient with values_batch_get support
│   ├── image_service.py                # Cloudinary uploads, asset listing (next_cursor), replace, delete
│   ├── ongoing_projects_service.py     # Ongoing projects CRUD & promote-to-draft workflow
│   ├── profile_service.py              # Profile & social links singleton service
│   ├── project_service.py              # Project CRUD, pinned sorting, public projection
│   ├── services_cms_service.py         # Services offerings CRUD
│   ├── settings_service.py             # Public site configuration & maintenance mode
│   └── skills_service.py               # Skills CRUD, ordering & category grouping
│
├── routes/
│   ├── public.py                       # /, /projects, /projects/<slug>, /contact, /send-daily-summary
│   ├── api.py                          # /api/projects, /api/projects/<slug>, /api/portfolio, /api/health
│   └── admin.py                        # /admin login, dashboard, CMS pages & protected /admin/api/*
│
├── templates/
│   ├── index.html                      # Public landing page
│   ├── projects.html                   # All published projects directory
│   ├── project_detail.html             # Project case study, carousel & custom video/shorts player
│   ├── maintenance.html                # Maintenance mode page
│   └── admin/                          # Modular Admin UI templates (dashboard, projects, media, profile, etc.)
│
├── static/
│   ├── css/
│   │   ├── styles.css                  # Public portfolio & project detail responsive styles
│   │   └── admin.css                   # Admin dashboard, media library & image converter/zoom styles
│   └── js/
│       ├── scripts.js                  # Public interactions, hydration, carousel, custom YouTube player
│       ├── projectsData.js             # Public project cards renderer & category filtering
│       └── admin.js                    # Admin fetch helpers, upload + media picker, image converter & touch zoom
│
└── tests/
    └── test_cms.py                     # Automated pytest suite (21 integration & unit tests)
```

---

## Local Development Setup

### 1. Clone & Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` (never commit `.env` or `creds.json`):
```env
FLASK_SECRET_KEY=<64-char-random-hex>
FLASK_ENV=development
SESSION_COOKIE_SECURE=False

ADMIN_EMAIL=your-email@gmail.com
ADMIN_PASSWORD=<strong-password-min-10-chars>
# Or use generated pbkdf2:sha256 hash instead of plaintext password:
# ADMIN_PASSWORD_HASH=

PROJECTS_SHEET_ID=<google-spreadsheet-id>
PROJECTS_WORKSHEET=Projects
VISITORS_WORKSHEET=Visitors
CONTACTS_WORKSHEET=Contacts
GOOGLE_SERVICE_ACCOUNT_JSON=<raw-json-or-base64-or-creds.json-path>

CLOUDINARY_CLOUD_NAME=<cloud-name>
CLOUDINARY_API_KEY=<api-key>
CLOUDINARY_API_SECRET=<api-secret>

MAIL_USER=your-gmail@gmail.com
MAIL_PASS=<16-char-gmail-app-password>

GEMINI_API_KEY=<google-ai-studio-gemini-api-key>
GEMINI_MODEL=gemini-3.6-flash
# Optional: GITHUB_TOKEN=<personal-access-token>
```

### 3. Run the App
```bash
python app.py
```
- **Public Site**: `http://localhost:5000/`
- **Projects Directory**: `http://localhost:5000/projects`
- **Admin CMS**: `http://localhost:5000/admin`

### 4. Seed Google Sheets Tabs (First Run)
Sign in to `/admin/settings` and click **Seed Empty Sheets** to ensure all 10 tabs exist (`Projects`, `OngoingProjects`, `Profile`, `Skills`, `Experience`, `Education`, `Services`, `Settings`, `Visitors`, `Contacts`). Share your spreadsheet with the Google Service Account `client_email` as **Editor**.

---

## API Overview

### Public Endpoints
| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/` | `GET` | Main portfolio page & daily visitor logging |
| `/projects` | `GET` | Full published projects directory |
| `/projects/<slug_or_id>` | `GET` | Case-study detail page + screenshot carousel + video/shorts |
| `/contact` | `POST` | Saves inquiry to `Contacts` sheet & emails admin + auto-reply |
| `/send-daily-summary` | `GET` | Emails today's visitor & inquiry counts |
| `/api/projects` | `GET` | JSON list of published projects (`featured`, `category`, `q`, `limit`) |
| `/api/projects/<slug_or_id>` | `GET` | JSON single published project |
| `/api/portfolio` | `GET` | Combined public portfolio metadata |
| `/api/health` | `GET` | Lightweight Render health check (`status`, `sheets_configured`) |

### Protected Admin APIs (`/admin/api/*`, CSRF + Session Required)
- CRUD & Reordering: `/admin/api/projects`, `/admin/api/skills`, `/admin/api/experience`, `/admin/api/education`, `/admin/api/services`, `/admin/api/ongoing`
- Ongoing Promotion: `POST /admin/api/ongoing/<id>/promote`
- Gemini AI Auto-Fill: `POST /admin/api/projects/ai-fill`, `POST /admin/api/gemini/test`
- Uploads & Cloudinary Media Library:
  - `POST /admin/api/images/upload` & `POST /admin/api/files/upload`
  - `GET /admin/api/cloudinary/assets` *(supports `resource_type`, `max_results`, `image_cursor`, `raw_cursor`)*
  - `POST /admin/api/cloudinary/assets/upload`, `/replace`, `/delete`, and `POST /admin/api/cloudinary/apply`
- System & Security: `/admin/api/profile`, `/admin/api/settings`, `/admin/api/settings/password`, `/admin/api/cache/refresh`, `/admin/api/sheets/test`, `/admin/api/sheets/seed`, `/admin/api/email/test`

---

## Security Design

- **No Secrets in Google Sheets**: Passwords, SMTP credentials, and API keys live strictly in `.env` / hosting environment variables.
- **Runtime + Hash Password Management**: Plaintext `ADMIN_PASSWORD` is hashed using `pbkdf2:sha256` on boot; `/admin/settings` generates a new `ADMIN_PASSWORD_HASH` for permanent update in `.env` / Render env vars.
- **CSRF & Cookie Protection**: Every admin state-changing request validates `X-CSRF-Token` via `hmac.compare_digest`. Cookies enforce `HttpOnly`, `SameSite=Lax`, and `Secure` in production.
- **Brute-Force Protection**: Configurable failed-login throttling (`LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCKOUT_SECONDS`).
- **Draft/Archive Isolation**: Public routes and `instance/public_cache.json` strictly exclude `draft` and `archived` items.

---

## Deployment on Render

Included [`render.yaml`](render.yaml) and [`Procfile`](Procfile) are preconfigured for Render:
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `gunicorn app:app --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT`
  *(1 worker + 4 threads keeps the in-memory CMS cache shared across requests so admin updates reflect immediately.)*
- **Health Check Path**: `/api/health`
- Set `FLASK_SECRET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` (or `ADMIN_PASSWORD_HASH`), `PROJECTS_SHEET_ID`, `GOOGLE_SERVICE_ACCOUNT_JSON`, `CLOUDINARY_*`, `MAIL_*`, `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.6-flash`, optional `GITHUB_TOKEN`, and `SESSION_COOKIE_SECURE=True` in Render Environment Variables.
- Enable **Allow delivery of PDF and ZIP files** in **Cloudinary Console → Settings → Security** so uploaded Resume PDFs open cleanly.

---

## Running Tests

```bash
python -m pytest tests/test_cms.py -v
```
Runs all **21 automated tests** covering public rendering, visitor tracking, contact emails, admin auth/CSRF/throttling, Sheets outage fallback, `values_batch_get` batch warming, Cloudinary uploads, 100+ cursor pagination, Gemini AI GitHub auto-fill & multi-model fallback, newest-first (`sort_order = 1`) auto-shifting, project case studies, and custom video embeds.

---

*For deeper CMS operations & Google Sheet schema notes, see [README-CMS.md](README-CMS.md).*
