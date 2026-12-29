# Curevita Research – Development TODO

**Project:** Curevita Research (https://curevita.org)
**Stack:** FastAPI · SQLAlchemy · Alembic · **SQLite** · Jinja2 · Bootstrap 5 · jQuery
**Last updated:** 2026-12-23 (v2)

**Legend:** `[ ]` not started · `[~]` in progress · `[x]` done
**Priority:** 🔴 Essential (Level 1) · 🟠 High (Level 2) · 🟢 Advanced (Level 3)

> Page IDs (P/A/ADM) refer to the scope document. Build shared modules first, then reuse them (see ARCHITECTURE.md).

---

## Scope Decisions (v2)

| Decision | Impact |
|---|---|
| **SQLite** is the default database for local **and** production | No PostgreSQL setup. Use SQLAlchemy + Alembic with `render_as_batch=True`, enable WAL mode and foreign keys, use SQLite FTS5 for search |
| **Journals are hosted externally** at https://curevitajournals.com | Curevita keeps only reference pages and direct links. No manuscript workflow, article storage, editorial board or peer-review system in this project |
| **No payment gateway / Payment Service** | Fees are shown as information. Payment status, if needed, is recorded manually by admin |
| **No Docker files, no CI pipeline, no Redis/worker queue** | Run directly with Uvicorn/Gunicorn behind Nginx; use FastAPI `BackgroundTasks` for emails and PDFs |

---

## Progress Overview

| Phase | Title | Priority | Status |
|---|---|---|---|
| 0 | Planning and documentation | 🔴 | [~] *(docs done; stakeholder sign-off pending)* |
| 1 | Project foundation | 🔴 | [x] |
| 2 | Core informational website | 🔴 | [ ] |
| 3 | Publishing and journal references | 🔴 | [ ] |
| 4 | Events and awards | 🔴 | [ ] |
| 5 | User dashboard | 🟠 | [ ] |
| 6 | Admin dashboard | 🟠 | [x] |
| 7 | Additional business modules | 🟠 | [x] |
| 8 | Advanced features | 🟢 | [ ] |
| 9 | Testing and deployment | 🔴 | [ ] |

---

## Phase 0 – Planning and Documentation 🔴

- [~] Finalize scope and confirm Level 1/2/3 priorities with stakeholders *(draft finalized in [SCOPE.md](SCOPE.md); formal sign-off & bank/UPI/legal text pending)*
- [x] Resolved decisions *(see [SCOPE.md](SCOPE.md#3-resolved-phase-0-decisions) and [ARCHITECTURE.md](ARCHITECTURE.md#14-architectural-decisions-log-adr))*:
  - [x] Session cookie (`curevita_session`, server-side SQLite sessions, `HttpOnly`, `SameSite=Lax`, `Secure` in prod)
  - [x] File storage location (local disk outside web root: `./uploads/` dev, `/var/lib/curevita/uploads/` prod)
  - [x] Confirm direct URLs for each journal on curevitajournals.com *(verified HTTP 200 live on 2026-12-23; FHIMA uses `/fhim/`)*
  - [x] DOI/ISBN: manual entry for books
  - [x] Data retention policy *(documented in [SCOPE.md](SCOPE.md#6-data-retention-policy) & [DATABASE.md](DATABASE.md#5-data-retention--backup-strategy); pending legal review)*
  - [x] How fees are collected (offline/external) and recorded by admin *(manual `pending`/`paid`/`waived` + mandatory `reference_note` + audit log)*
- [x] Create wireframes / UI design for key layouts (public, dashboard, admin) — [WIREFRAMES.md](WIREFRAMES.md)
- [x] Write documentation set:
  - [x] README.md
  - [x] ARCHITECTURE.md
  - [x] TODO.md
  - [x] SCOPE.md
  - [x] SRS.md
  - [x] DATABASE.md
  - [x] API_DOCUMENTATION.md *(FHIMA URLs updated)*
  - [x] ROUTES.md
  - [x] CHANGELOG.md
  - [x] TESTING.md
  - [x] SECURITY.md
  - [x] CONTRIBUTING.md
- [x] Update README.md and ARCHITECTURE.md to reflect SQLite, external journals and removed items

---

## Phase 1 – Project Foundation 🔴

### Setup
- [x] Initialize Git repository, branching strategy and `.gitignore` (include `*.db`, `uploads/`)
- [x] Create project structure (`app/`, `migrations/`, `tests/`)
- [x] `requirements.txt` with pinned versions
- [x] `.env.example` and `core/config.py` (Pydantic settings)
- [x] Linting and formatting (ruff/black) and optional pre-commit hooks

### Database (SQLite)
- [x] Default `DATABASE_URL=sqlite:///./db/curevita.db` for local and production
- [x] SQLAlchemy engine/session setup (`core/database.py`) with `check_same_thread=False`
- [x] Enable `PRAGMA foreign_keys=ON` and `journal_mode=WAL` on connect
- [x] SQLAlchemy base model with `id`, `created_at`, `updated_at`, soft delete mixin
- [x] Alembic initialization with `render_as_batch=True` (required for SQLite ALTER TABLE)
- [x] First migration
- [x] Seed script (roles, permissions, default admin, site settings)
- [x] Database file location and permissions defined for production *(see [DATABASE.md](DATABASE.md#11-file-location--permissions) and [SECURITY.md](../SECURITY.md#11-sqlite-specific-security))*

### Core app
- [x] FastAPI app factory in `main.py`
- [x] Error handling (404, 403, 500 pages and JSON errors)
- [x] Logging with request IDs
- [x] `/health` endpoint
- [x] Middleware: CSRF, rate limiting (in-memory), security headers, audit hooks

### Authentication and RBAC
- [x] User and role models
- [x] Password hashing and security utilities (`core/security.py`)
- [x] Register (A02), login (A01), logout
- [x] Email OTP verification (A03)
- [x] Forgot/reset password (A04, A05)
- [x] Auth dependencies and role/permission guards (`core/dependencies.py`)
- [x] Admin login (ADM01)

### Templates and static assets
- [x] `base.html` with layouts for public, auth, user and admin
- [x] Header, footer and dynamic navigation (primary, secondary, utility)
- [x] Reusable components: cards, pagination, filters, alerts, form macros
- [x] `base.css`, `components.css`, `common.js`
- [x] Bootstrap 5 and Bootstrap Icons integration
- [x] Responsive checks (desktop, tablet, mobile) *(responsive offcanvas/grid/viewport markup verified; visual browser audit scheduled in Phase 9)*

### Shared services (core versions)
- [x] File Service (validated uploads, local storage, secure downloads)
- [x] Notification Service (email templates, sent via `BackgroundTasks`)
- [x] Audit log service

---

## Phase 2 – Core Informational Website 🟢

### CMS foundation
- [x] Models: pages, sections, banners, menus, news, testimonials, site settings, SEO meta
- [x] Database-driven navigation
- [x] SEO: meta tags, Open Graph, `sitemap.xml`, `robots.txt`
- [x] Contact form and contact message storage (Contact Us)
- [x] External link model/setting for curevitajournals.com references

### Pages
- [x] P01 Home: hero banners, services, featured journals (links), latest books, events, news, newsletter, social links *(books/events slots ready for Phases 3 & 4)*
- [x] P02 About Us: history, vision, mission, values, leadership, advisory councils, achievements
- [x] P10 / P75–P76 News and Notifications: list, filters, search, pagination, details, attachments, sharing
- [x] P14 Testimonials: categories, approval, featured

### R&D and Laboratory (P03, P18–P24)
- [x] Lab service catalog and detail pages
- [x] Pages: R&D, Biologics, Small Molecule, Drug Discovery, Advanced Analysis, Equipment & Reagents
- [x] Enquiry and quotation form with document upload (P24)
- [x] Enquiry tracking

### Internships and Certifications (P04, P25–P31)
- [x] Program models (internship, training, certification, FDP, assessment)
- [x] Program listing and details pages
- [x] Internship application form (P30)
- [x] Eligibility checking
- [x] Certificate verification page (P31)

### Collaboration (P12, P84–P90)
- [x] Collaboration pages by category (academic, hospital, laboratory, industry, MoU)
- [x] Partnership enquiry form with documents (P90)
- [x] MoU request and tier information

### Global features
- [x] Global search (books, events, news, programs) using SQLite FTS5
- [x] Newsletter subscription
- [x] Admin CMS screens for the above content (basic versions)

---

## Phase 3 – Publishing and Journal References 🟢

### Writing and publishing (P05, P32–P44)
- [x] Service catalog, packages and pricing pages (pricing shown as information)
- [x] Pages: Writing, Manuscript, Literature Review, Thesis, Editing, Book Publishing, Audio Book, Multiformat, Packages, Author Spotlight, Guidelines
- [x] Writing and Publishing Enquiry form (6 sections) with uploads (P42)
- [x] Book Publication Registration (P43)
- [x] Enquiry tracking

### Journals – reference and links only (P06, P45–P53)
- [x] Journal directory page listing FHIMA, FERI, CRIN, CIBDI and FAAI with name, short description and **direct links** to curevitajournals.com
- [x] Journal detail pages as lightweight reference pages (scope summary + "Visit journal" button) or direct redirect
- [x] Direct links for: journal submission (P47), author guidelines (P48), peer review information (P49), published articles (P50, P51), editorial board (P52)
- [x] Open external links in a new tab with `rel="noopener noreferrer"`
- [x] Store journal links in the database/settings so admins can edit them without code changes
- [x] Featured journals block on Home linking out
- [x] Published books catalog and purchase links (P53)

**Removed from this project (handled on curevitajournals.com):** manuscript submission and review workflow, reviewer assignment, article storage and search, article PDF and DOI pages, editorial board profiles.

---

## Phase 4 – Events and Awards 🟢

### Shared building blocks (build first)
- [x] **Application Framework**: configurable forms, fields, status workflow, history
- [x] Fee information fields on events, awards and programs (amount shown only)
- [x] Manual payment record: admin marks "paid / unpaid" with reference note
- [x] Refactor internships, collaboration and publishing forms onto the Application Framework where suitable

### Events (P07, P54–P64)
- [x] Event model supporting conferences, workshops, webinars, seminars, FDPs
- [x] Conference directory and detail pages
- [x] Workshop and webinar directories
- [x] Event registration (P58)
- [x] Abstract submission (P59) and paper submission (P60) for events
- [x] Speaker registration (P61)
- [x] Event gallery (P64)
- [x] Participant management
- [x] Event certificates (P63)

### Awards (P08, P65–P74)
- [x] Award directory, details, categories and subject tracks
- [x] Honorary doctorate nominations (P69)
- [x] Individual and institutional nomination form (P70)
- [x] Nomination documents upload (P71)
- [x] Nomination tracking (P73)
- [x] Award winners page (P74)

### Apply Now (P09)
- [x] Centralized application directory
- [x] Category selection and dynamic forms
- [x] Authentication requirement and redirect-back flow
- [x] Research paper submission entry links to curevitajournals.com

---

## Phase 5 – User Dashboard 🟢

- [x] A06 Dashboard overview (stats, recent activity)
- [x] A07 My Profile (personal and academic info, ORCID)
- [x] A08 / A09 My Applications and application details with status timeline
- [x] A10 My Submissions (event abstracts/papers and publishing enquiries; journal manuscripts are tracked on curevitajournals.com)
- [x] A11 My Payments (simple record of fees and manual payment status)
- [x] A12 My Certificates with download
- [x] A13 My Documents
- [x] A14 Notifications (in-app and email preferences)
- [x] A15 Support tickets (create, reply, close)
- [x] Event and internship registration views
- [x] Award nomination views

---

## Phase 6 – Admin Dashboard 🟠

### Core
- [x] ADM02 Dashboard: statistics and charts
- [x] ADM03 User management (roles, activate/deactivate)
- [x] ADM27 Audit logs viewer
- [x] ADM26 Website settings (including external journal links)
- [x] Reusable admin CRUD pattern (list, search, filters, pagination, status change, export)

### Content
- [x] ADM04 Content management
- [x] ADM05 Banners
- [x] ADM06 News
- [x] ADM18 Testimonials (approve/feature)
- [x] ADM24 Contact enquiries
- [x] ADM23 Email templates and notification settings

### Operations
- [x] ADM07 Events (registrations, abstracts, speakers, certificates)
- [x] ADM08 Internships (programs, batches, enrollments, results, certificates)
- [x] ADM09 Laboratory (services, enquiries, quotations)
- [x] ADM10 Publication enquiries and packages
- [x] ADM11 Journals: manage journal reference entries and links only
- [x] ADM13 Books and authors
- [x] ADM14 Awards and categories
- [x] ADM15 Nomination review (verify documents, approve/reject, publish winners)
- [x] ADM16 Collaboration enquiries
- [x] ADM22 Payment records (manual verification and notes; no gateway or refunds engine)
- [x] ADM25 Reports and analytics with CSV/Excel/PDF export

---

## Phase 7 – Additional Business Modules 🟠

### CurevitaHelp (P11, P77–P83)
- [x] Career, research and internship opportunity listings with filters
- [x] Institutional directory, profile pages and listing submission
- [x] Membership/promotional plans (information and enquiry; manual payment record)
- [x] Advertisement enquiry form
- [x] Admin management for listings and plans

### Curevita Shop (P15, ADM19)
- [x] Product categories and listing
- [x] Product details and search
- [x] External marketplace links
- [x] Recommendations
- [x] Admin product management

### Technology Business Incubator (P16, P98–P106, ADM20)
- [x] Overview, verticals (six), pre-incubation, core incubation and scale-up pages
- [x] Mentorship page and mentor management
- [x] Startup application and founder profiles
- [x] Project submission
- [x] Incubator dashboard: milestones, funding, IP/patent info, commercialization tracking
- [x] Startup portfolio

### Earn with Curevita (P13, P91–P97, ADM17)
- [x] Program pages and candidate registration
- [x] Referral code generation
- [x] Referral tracking and attribution
- [x] Commission rules and calculation
- [x] Earnings dashboard and history
- [x] Payout requests and admin approval (recorded manually)

---

## Phase 8 – Advanced Features 🟢

### Free Facilities (P17, P107–P117, ADM21)
- [ ] Free facilities overview, free events, open-access resources, mentorship
- [ ] BMI calculator (P111)
- [ ] BMR and TDEE calculator (P112)
- [ ] WHR calculator (P113)
- [ ] Body fat estimator (P114)
- [ ] Wellbeing assessment: stress/burnout, mood, cognitive/sleep, wellbeing index (P115)
- [ ] Lifestyle audit: posture, Ayurvedic lifestyle, energy, routine, yoga/pranayama, meditation (P116)
- [ ] Unified Health Report with summary, one-click copy, PDF print and educational disclaimer (P117)
- [ ] Privacy review: consent before storing any results
- [ ] Open-access reading section links to curevitajournals.com where applicable

### Analytics and automation
- [ ] Visitor analytics integration
- [ ] Business dashboards and advanced reports
- [ ] Simple scheduled jobs (cron or in-app scheduler): event reminders, token cleanup, SQLite backup

---

## Phase 9 – Testing and Deployment 🔴

### Testing
- [ ] Unit tests (services, utilities, calculators)
- [ ] Integration tests (application workflows) using a temporary SQLite database
- [ ] API tests (HTTPX / TestClient)
- [ ] UI tests for key journeys: register, apply, event registration, nomination
- [ ] Security tests: access control, upload abuse, CSRF, rate limits, OWASP checks
- [ ] Performance tests for listings, search and uploads (including SQLite write concurrency)
- [ ] Accessibility and cross-browser checks
- [ ] Verify all external journal links resolve correctly

### Deployment (no Docker)
- [ ] Production server setup (Linux, Python virtual environment)
- [ ] Run app with Gunicorn + Uvicorn workers under `systemd`
- [ ] Nginx configuration (TLS, static/media caching, upload size limits)
- [ ] Production settings: HTTPS, HSTS, secure cookies, debug off
- [ ] Alembic `upgrade head` step in release routine
- [ ] SQLite production hardening: WAL mode, database file outside web root, correct permissions, limited worker count to reduce write contention
- [ ] Automated SQLite backups (use `sqlite3 .backup` or `VACUUM INTO`) plus uploads backup, with restore test
- [ ] Monitoring: uptime checks, error logging, log rotation
- [ ] Data migration from the existing site (content, news, books)
- [ ] SEO redirects from old URLs
- [ ] Go-live checklist and rollback plan
- [ ] Admin and editor training / handover documentation

---

## Cross-Cutting Tasks (Ongoing)

- [ ] Keep CHANGELOG.md updated each release
- [ ] Keep migrations small and reversible (batch mode for SQLite)
- [ ] Code review for every pull request
- [ ] Review dependencies for security updates monthly
- [ ] Update ROUTES.md and API_DOCUMENTATION.md as endpoints change
- [ ] Update DATABASE.md when models change
- [ ] Legal pages: Privacy Policy, Terms and Conditions, Refund Policy, Cookie notice
- [ ] Performance review of slow queries

---

## Backlog / Ideas

- [ ] Two-factor authentication for admin accounts
- [ ] Multilingual support
- [ ] Mobile app or PWA
- [ ] Online payment gateway (only if the business decides to add it later)
- [ ] Move to PostgreSQL if traffic or write concurrency outgrows SQLite
- [ ] Docker and CI pipeline (if the team adopts them later)
- [ ] Live chat or chatbot support