# Curevita Research Platform

Official web platform for **Curevita Research** (<https://curevita.org>), a research, academic publishing, laboratory services, education and innovation platform.

The platform has three interfaces:

1. **Public Website** – open to all visitors.
2. **User Dashboard** – for registered users (applications, event/publishing submissions, payment status records, certificates).
3. **Admin Dashboard** – for managing content, operations, manual payment records, users and audit logs.

> **Scope v2 highlights:**
> - **SQLite** is the default database for both local development and production (WAL mode, foreign keys enforced, FTS5 full-text search).
> - **Journals are hosted externally** at <https://curevitajournals.com>. This platform maintains only reference pages and verified direct links — no manuscript workflow, peer-review system, article storage or editorial board management.
> - **No online payment gateway.** Fees are displayed as informational amounts; payments are collected offline/externally and recorded manually by admins with a reference note.
> - **Direct server deployment** using Gunicorn + Uvicorn workers under `systemd` behind Nginx (no Docker, no CI pipeline, no Redis/worker queue).

---

## Table of Contents

- [Overview](#overview)
- [Technology Stack](#technology-stack)
- [Features by Module](#features-by-module)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Database and Migrations](#database-and-migrations)
- [Running the Application](#running-the-application)
- [Production Deployment (No Docker)](#production-deployment-no-docker)
- [Testing](#testing)
- [Architecture Principles](#architecture-principles)
- [Development Roadmap](#development-roadmap)
- [Project Documentation](#project-documentation)
- [Security](#security)
- [Contributing](#contributing)
- [License](#license)

---

## Overview

Curevita Research provides:

- Research and development services and laboratory solutions
- Internships, training, FDPs and certifications
- Academic writing, editing and book/multiformat publication services
- Book catalog and **reference links** to Curevita's five external journals
- International conferences, workshops, webinars and seminars
- Awards, nominations and honorary recognition
- Institutional collaborations and MoUs
- CurevitaHelp (careers, fellowships, institutional directory and promotions)
- Earn with Curevita (referral and affiliate programs)
- Curevita Shop (catalog with external marketplace links)
- Technology Business Incubator (CBAT-TBI)
- Free academic and health/wellbeing facilities

> **Note:** Some dashboard, tracking, referral and manual fee-recording capabilities are proposed implementation features extending the original website draft.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| Backend | Python 3.11+, FastAPI, Pydantic v2, server-side session cookies |
| ORM / Migrations | SQLAlchemy 2.x, Alembic (`render_as_batch=True` for SQLite) |
| Database | **SQLite 3** (WAL mode, `PRAGMA foreign_keys=ON`, FTS5 full-text search) |
| Frontend | HTML5, CSS3, JavaScript, jQuery, Jinja2 templates, Bootstrap 5, Bootstrap Icons |
| Background Tasks | FastAPI `BackgroundTasks` (emails, PDF generation) |
| File Storage | Local disk outside the web root (permission-checked download routes) |
| Deployment | Linux, Python venv, Gunicorn + Uvicorn workers (`systemd`), Nginx, TLS |
| Testing | Pytest, HTTPX, FastAPI `TestClient`, browser-based UI testing |

---

## Features by Module

### Public Website

| Module | Highlights |
|---|---|
| Main Website | Home, About Us, News & Notifications, Testimonials, Contact, Apply Now directory |
| R&D & Laboratory | Service catalog, technical specifications, enquiries, quotations, sample info |
| Internships & Certifications | Programs, online registration, batches, assessments, certificate generation & verification |
| Writing & Publication | Writing services, packages, pricing info, 6-section enquiry form, book publication registration |
| Books & Journals | Published book catalog (manual ISBN/DOI entry), purchase links, **journal directory & reference links** to curevitajournals.com |
| Conferences & Events | Event listings, registration, abstract/paper submission, speakers, fee info, certificates, gallery |
| Awards | Categories, subject tracks, individual/institutional & honorary doctorate nominations, tracking, winners |
| CurevitaHelp | Career/research/internship listings, institutional directory, promotional plan enquiries |
| Collaboration | Partnership enquiries, institutional registration, MoU requests and tiers |
| Earn with Curevita | Programs, referral codes, tracking, commissions, manual payout requests |
| Curevita Shop | Product catalog, categories, search, recommendations, external marketplace links |
| Technology Business Incubator | Six verticals, pre/core/scale-up stages, mentors, startup/project applications, milestones |
| Free Facilities | Free events, open-access resources (linking out where applicable), BMI/BMR/TDEE/WHR/body-fat calculators, wellbeing screening, lifestyle audit, unified PDF health report |

### External Journal Portfolio (`curevitajournals.com`)

| Code | Journal Title | Verified Direct URL |
|---|---|---|
| **FHIMA** | Frontiers of Health Innovations and Medical Advances | <https://curevitajournals.com/fhim/home> |
| **FERI** | Frontiers in Environmental Revolutionary Innovation | <https://curevitajournals.com/feri/home> |
| **CRIN** | Curevita Research International Nexus | <https://curevitajournals.com/crin/home> |
| **CIBDI** | Curevita Innovation of BioData Intelligence | <https://curevitajournals.com/cibdi/home> |
| **FAAI** | Frontiers of Agri & Animal Innovation | <https://curevitajournals.com/faai/home> |

> Note: FHIMA's live URL slug on `curevitajournals.com` is `fhim` (not `fhima`). All links are stored in the database so admins can edit them via ADM11 without code changes, and always open in a new tab with `rel="noopener noreferrer"`.

### Incubation Verticals

1. Biotechnology
2. Pharmacy and Drug Discovery
3. Laboratory Technology
4. Clinical and Healthcare Technology
5. Smart Agriculture
6. AI and Computational Technologies

### User Dashboard

Profile management (including ORCID), application tracking, event abstract/paper submissions & publishing enquiries, fee and manual payment status history, certificate downloads, document management, notifications and support tickets. *(Journal manuscripts are tracked externally on `curevitajournals.com`.)*

### Admin Dashboard

Statistics and analytics, user management, CMS, banners, news, events, internships, laboratory, publications, journal reference links (**no ADM12 manuscript management**), books, awards and nomination review, collaboration, affiliate management, testimonials, shop, incubator, free facilities, manual payment records (pending/paid/waived with reference note), email templates, contact enquiries, reports/exports, website settings and append-only audit logs.

### Shared Features

Responsive design, database-driven navigation, global search (SQLite FTS5), filters, pagination, validated local file uploads, email notifications (`BackgroundTasks`), OTP email verification, PDF generation, SEO management (`sitemap.xml`, `robots.txt`), RBAC (`super_admin`, `admin`, `editor`, `reviewer`, `user`), audit logs, CMS, and security controls (CSRF, rate limiting, security headers, ownership checks).

---

## Project Structure

```text
Curevita_Research/
├── app/
│   ├── main.py              # FastAPI app factory, middleware, router registration
│   ├── core/                # config, database (SQLite WAL), security, csrf, logging, exceptions
│   ├── dependencies/        # auth, database session, RBAC/permission guards
│   ├── models/              # SQLAlchemy 2.x ORM models
│   ├── schemas/             # Pydantic v2 request/response schemas
│   ├── repositories/        # data access layer (queries & persistence)
│   ├── services/            # business logic & shared services (files, notifications, pdf, audit, search)
│   ├── views/               # HTML page views (Jinja2 responses & redirects)
│   │   ├── public/          # public pages (P01–P117)
│   │   ├── auth.py          # login, register, OTP, password reset, admin login (A01–A05, ADM01)
│   │   ├── user_dashboard.py   # user dashboard pages (A06–A15)
│   │   └── admin_dashboard.py  # admin dashboard pages (ADM02–ADM27, excl. ADM12)
│   ├── api/                 # JSON API endpoints only
│   │   ├── v1/              # versioned REST endpoints under /api/v1/...
│   │   └── system.py        # /health, /robots.txt, /sitemap.xml
│   ├── templates/           # Jinja2 templates (base.html, components/, public/, auth/, user/, admin/)
│   └── static/
│       ├── css/             # base.css, components.css, pages/
│       ├── js/              # common.js, pages/
│       ├── images/
│       ├── documents/
│       └── favicon/
├── migrations/              # Alembic migrations (render_as_batch=True)
├── tests/                   # unit/, integration/, api/, ui/, security/
├── docs/                    # SCOPE, SRS, ARCHITECTURE, DATABASE, API_DOCUMENTATION, ROUTES, WIREFRAMES, TESTING, TODO
├── db/                      # Local SQLite database directory (gitignored)
├── uploads/                 # Local uploaded files outside web root (gitignored)
├── requirements.txt         # Pinned Python dependencies
├── .env.example             # Environment variable template
├── .gitignore
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
└── README.md
```

---

## Getting Started

### Prerequisites

- Python **3.11+** (3.12 recommended)
- SQLite 3.35+ with FTS5 enabled (bundled with standard Python 3.11+ builds)
- Git

*(No PostgreSQL, Redis or Docker required.)*

### Installation

```bash
# 1. Clone the repository
git clone <repository-url> Curevita_Research
cd Curevita_Research

# 2. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create your environment file
cp .env.example .env             # Windows PowerShell: Copy-Item .env.example .env

# 5. Create local data directories (if not created automatically)
mkdir -p db uploads
```

---

## Configuration

Copy `.env.example` to `.env` and update values as needed:

```env
# Application
APP_NAME=Curevita Research
APP_ENV=development
DEBUG=true
SECRET_KEY=replace-with-a-long-random-secret
ALLOWED_HOSTS=localhost,127.0.0.1

# Database (SQLite for local and production)
DATABASE_URL=sqlite:///./db/curevita.db

# Sessions
SESSION_COOKIE_NAME=curevita_session
SESSION_IDLE_TIMEOUT_MINUTES=60
SESSION_ABSOLUTE_TIMEOUT_HOURS=24
SESSION_COOKIE_SECURE=false        # true in production (HTTPS)

# External Journals Site
JOURNALS_SITE_URL=https://curevitajournals.com

# Email / OTP (SMTP)
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
EMAIL_FROM=noreply@curevita.org

# File Storage (local disk outside web root)
UPLOAD_DIR=./uploads
MAX_UPLOAD_SIZE_MB=20

# Health Tools / Privacy
ALLOW_HEALTH_DATA_SAVE=true
```

> Never commit `.env`, `*.db*`, or `uploads/` to version control. Variable names align with `app/core/config.py`.

---

## Database and Migrations

SQLite requires no separate server setup. On every connection, `app/core/database.py` enables:

```sql
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=5000;
```

Run migrations with Alembic (configured with `render_as_batch=True` for SQLite `ALTER TABLE` support):

```bash
# Apply all migrations (creates db/curevita.db if missing)
alembic upgrade head

# Create a new migration after changing models
alembic revision --autogenerate -m "describe your change"

# Roll back one migration
alembic downgrade -1

# Seed roles, permissions, default admin, site settings and journal links
python -m app.scripts.seed
```

---

## Running the Application

Development server with auto-reload:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Website: <http://127.0.0.1:8000>
- Health check: <http://127.0.0.1:8000/health>
- Interactive API docs (Swagger, local/dev only): <http://127.0.0.1:8000/docs>
- ReDoc (local/dev only): <http://127.0.0.1:8000/redoc>

---

## Production Deployment (No Docker)

Curevita runs directly on a Linux server using a Python virtual environment:

1. **Application server:** Gunicorn with Uvicorn workers (`uvicorn.workers.UvicornWorker`) managed by `systemd`, running as a dedicated non-root user. Use a modest worker count (e.g., 2–4) to keep SQLite write contention low.
2. **Reverse proxy:** Nginx terminating TLS (Let's Encrypt), serving `/static/` directly with long cache headers, enforcing `client_max_body_size` and `limit_req`, setting security headers/HSTS, and blocking direct access to `.env`, `.git`, `*.db*`, and uploads.
3. **Storage & permissions:**
   - SQLite database at `/var/lib/curevita/db/curevita.db` (`0600`, dir `0700`, outside web root).
   - Uploads at `/var/lib/curevita/uploads/` (`0700`, outside web root), served only via permission-checked FastAPI routes.
4. **Configuration:** `APP_ENV=production`, `DEBUG=false`, `SESSION_COOKIE_SECURE=true`, strong `SECRET_KEY`, restrict or disable `/docs` and `/redoc`.
5. **Backups:** Automated daily backups via `sqlite3 /var/lib/curevita/db/curevita.db ".backup /backups/curevita-$(date +%F).db"` (or `VACUUM INTO`) plus `uploads/`, encrypted off-server with tested restores.
6. **Release step:** Back up the database, pull release, `pip install -r requirements.txt`, `alembic upgrade head`, restart the `systemd` service, verify `/health`.

---

## Testing

```bash
# Run full test suite (uses a temporary SQLite database)
pytest

# With coverage
pytest --cov=app tests/

# Run specific categories
pytest tests/unit/
pytest tests/integration/
pytest tests/api/
pytest tests/security/
```

See [docs/TESTING.md](docs/TESTING.md) for the complete testing strategy and release checklist.

---

## Architecture Principles

Do not build every page as an independent application. Use reusable modules and shared workflows:

- Conferences, workshops, webinars, seminars and FDPs share a single **event management** module.
- Award nominations, internships, collaboration, incubator and ambassador applications share a configurable **Application Framework**.
- Books, writing services and journal reference links live cleanly inside the **publishing** domain (manuscripts stay on `curevitajournals.com`).
- Fees are informational; offline payment verification uses one **manual payment record** service.
- All notifications use one **notification service** (`BackgroundTasks` + admin-editable email templates).
- All uploads go through one centralized **file service** storing files on local disk outside the web root.
- Public, dashboard and admin pages reuse shared **layouts, macros and components**.

Code follows a strict layered design: `views/api → services → repositories → models`.

---

## Development Roadmap

| Phase | Scope | Priority |
|---|---|---|
| 0 | Planning and documentation | 🔴 Essential |
| 1 | Project foundation: FastAPI, SQLite, SQLAlchemy, Alembic, base templates, auth, RBAC | 🔴 Essential |
| 2 | Core informational website: Home, About, R&D/Lab, Internships, Collaboration, Contact, CMS, FTS5 search | 🔴 Essential |
| 3 | Publishing and journal references: writing services, book catalog, verified links to curevitajournals.com | 🔴 Essential |
| 4 | Events and awards: conferences, registration, abstracts, awards, nominations, Application Framework | 🔴 Essential |
| 5 | User dashboard: profile, tracking, manual payment records, documents, notifications, certificates | 🟠 High |
| 6 | Admin dashboard: CMS, users, applications, publishing, events, awards, journal links, payment records, reports, audit logs | 🟠 High |
| 7 | Business modules: CurevitaHelp, Shop, Incubator, Earn with Curevita | 🟠 High / 🟢 Advanced |
| 8 | Advanced features: free facilities, health calculators, wellbeing & lifestyle assessments, PDF reports, analytics, scheduled jobs | 🟢 Advanced |
| 9 | Testing and deployment: full test suites, Gunicorn + systemd + Nginx rollout, SQLite hardening, backup & monitoring | 🔴 Essential |

### Delivery Levels

| Level | Scope | Priority |
|---|---|---|
| **Level 1** | Core website, CMS, auth/RBAC, publishing & journal links, events, awards, Application Framework, testing & deployment | Essential |
| **Level 2** | User dashboard, admin dashboard, manual payment records, CurevitaHelp, collaboration, shop, incubator | High |
| **Level 3** | Earn with Curevita (affiliate earnings), free facilities & health tools, advanced analytics, scheduled automation | Advanced |

---

## Project Documentation

| File | Purpose |
|---|---|
| [README.md](README.md) | Project setup, configuration and overview |
| [docs/SCOPE.md](docs/SCOPE.md) | Finalized project scope (v2), priorities and resolved decisions |
| [docs/SRS.md](docs/SRS.md) | Software Requirements Specification |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System architecture and ADRs |
| [docs/DATABASE.md](docs/DATABASE.md) | SQLite database design, ERD, FTS5 and retention policy |
| [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | JSON API (`/api/v1`) specifications |
| [docs/ROUTES.md](docs/ROUTES.md) | HTML page routes and external link mapping |
| [docs/WIREFRAMES.md](docs/WIREFRAMES.md) | UI wireframes and layout specifications |
| [docs/TODO.md](docs/TODO.md) | Phase-wise development task tracker |
| [docs/TESTING.md](docs/TESTING.md) | Testing strategy and release gates |
| [CHANGELOG.md](CHANGELOG.md) | Version history |
| [SECURITY.md](SECURITY.md) | Vulnerability reporting policy and security requirements |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development guidelines and PR workflow |

---

## Security

- CSRF protection on all state-changing browser requests and rate limiting (Nginx + in-memory app limiter)
- Server-side session cookies (`HttpOnly`, `Secure` in production, `SameSite=Lax`)
- Role-based access control (`super_admin`, `admin`, `editor`, `reviewer`, `user`) with ownership checks
- Strict file upload validation (extension, MIME, magic bytes, size limit, random names outside web root)
- Email OTP verification and hashed single-use password reset tokens
- Append-only admin audit logs (ADM27)
- Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md)

---

## Contributing

1. Create a feature branch: `git checkout -b feature/your-feature`
2. Follow the layered structure and reuse shared services.
3. Write or update tests for your changes (using temporary SQLite fixtures).
4. Run `pytest` and linters (`ruff`, `black`) before committing.
5. Open a pull request with a clear description.

See [CONTRIBUTING.md](CONTRIBUTING.md) for full guidelines.

---

## License

Copyright © Curevita Research. All rights reserved.
*(Update this section if a different license applies.)*
