# Curevita Research Platform – System Architecture

**Project:** Curevita Research (https://curevita.org)
**Document status:** v2.0 (Phase 0 Baseline)
**Stack:** Python 3.11+ · FastAPI · SQLAlchemy 2.x · Alembic · **SQLite (WAL + FTS5)** · Jinja2 · Bootstrap 5 · jQuery
**Deployment:** Linux · Gunicorn + Uvicorn workers (`systemd`) · Nginx · Local disk storage (no Docker, no Redis, no CI pipeline)

> Some components described here (dashboards, referrals, tracking, manual fee verification) are proposed implementation designs extending the original website draft.
>
> **v2 scope alignment:** SQLite is used for both local and production; journals are hosted externally on <https://curevitajournals.com> (reference links only); there is no online payment gateway; fees are collected offline/externally and recorded manually by admins; no Docker, CI pipeline, or Redis/worker queue are included.

---

## 1. Goals and Principles

### 1.1 Architectural goals

- Serve three interfaces from one deployable codebase: **Public Website**, **User Dashboard**, and **Admin Dashboard**.
- Support 117 public page entries (with P47–P52 linking externally to `curevitajournals.com`), 15 user account pages (A01–A15), and 26 admin pages (ADM01–ADM27, excluding removed ADM12).
- Keep operations lean, single-host friendly, and inexpensive (SQLite + local disk + `BackgroundTasks`).
- Deliver in three priority levels (Level 1 Essential, Level 2 High, Level 3 Advanced) without architectural rework.

### 1.2 Guiding principles

| Principle | Meaning |
|---|---|
| Modular monolith | One deployable application, organized into clear layers (`views/` for HTML, `api/` for JSON, `services/` for logic) |
| Reuse over duplication | Shared Event, Application Framework, Publishing, Manual Payment Record, Notification, File, PDF, and Search services |
| Layered design | `views/api → services → repositories → models`, with no layer skipping |
| Configuration over code | Dynamic forms, menus, banners, site settings, and external journal links stored in SQLite |
| Secure by default | CSRF, rate limiting, RBAC, ownership checks, validated local uploads, append-only audit logs |
| Explicit migration path | Clean service interfaces allow future upgrades (e.g., PostgreSQL, S3, Redis queue, payment gateway) without rewriting views or API endpoints |

---

## 2. High-Level System Architecture

```mermaid
flowchart TB
    U[Visitors / Users / Admins] --> N[Nginx<br/>TLS, static files, rate limit, reverse proxy]
    N --> A[FastAPI Application<br/>Gunicorn + Uvicorn workers via systemd]

    subgraph App[Application Process]
        direction TB
        MW[Middleware<br/>Request ID, security headers, CSRF, in-memory rate limit, audit hooks]
        R[Views & API<br/>app/views/ HTML · app/api/ JSON]
        S[Service Layer<br/>Domain + Shared Services]
        RP[Repository Layer<br/>SQLAlchemy 2.x]
        BG[FastAPI BackgroundTasks<br/>Emails, PDF generation]
        MW --> R --> S --> RP
        S --> BG
    end

    A --- App
    RP --> DB[(SQLite 3<br/>WAL + FK + FTS5)]
    S --> FS[(Local Disk Storage<br/>uploads/ outside web root)]
    BG --> SMTP[SMTP Email Provider]
    BG --> FS
    U -.->|target=_blank, rel=noopener noreferrer| EXT[curevitajournals.com<br/>External Journals Platform]
```

### 2.1 Runtime tiers

| Tier | Component | Responsibility |
|---|---|---|
| Edge | Nginx | TLS termination, HTTP→HTTPS redirect, static file caching, `limit_req`, `client_max_body_size`, security headers, blocking `.db`/`.env`/`.git` |
| Application | FastAPI via Gunicorn + Uvicorn (`systemd`) | Routing, Pydantic validation, business rules, Jinja2 SSR, `/api/v1` JSON endpoints |
| Data | SQLite 3 (local disk, outside web root) | Primary relational store (`WAL`, `foreign_keys=ON`, `busy_timeout=5000`) and FTS5 full-text search |
| Storage | Local filesystem (`./uploads/` dev, `/var/lib/curevita/uploads/` prod) | Uploaded documents, attachments, generated PDFs, profile photos; never served directly by Nginx |
| Async | FastAPI `BackgroundTasks` | Lightweight emails, OTP delivery, PDF rendering, export preparation |
| External | SMTP provider & `curevitajournals.com` | Transactional emails; external journal hosting, manuscript submission, peer review & articles |

---

## 3. Application Layering

```mermaid
flowchart LR
    A[Router / View] -->|Pydantic schema| B[Service]
    B -->|domain objects| C[Repository]
    C -->|SQLAlchemy 2.x| D[(SQLite WAL + FTS5)]
    B --> E[Shared services:<br/>applications, payment records, files, notifications, PDF, search, audit]
```

| Layer | Location | Responsibility | Must not |
|---|---|---|---|
| Views (HTML) | `app/views/` | Server-rendered Jinja2 pages & redirects, FastAPI `Depends(...)` guards | Contain business rules or raw SQL |
| API (JSON) | `app/api/v1/` | JSON REST endpoints, Pydantic response shaping, FastAPI `Depends(...)` guards | Render HTML or contain business rules |
| Schema | `app/schemas/` | Pydantic v2 request/response validation | Hold side effects or DB logic |
| Service | `app/services/` | Business logic, workflow orchestration, transaction boundaries, calling shared services | Render HTML or build SQL strings |
| Repository | `app/repositories/` | SQLAlchemy ORM queries, pagination, filtering, FTS5 parameterized search | Contain business decisions |
| Model | `app/models/` | SQLAlchemy table definitions, mixins, relationships, indexes | Call services, views, or API handlers |

### 3.1 Rendering approach

- **Public, Auth, User, and Admin pages:** Server-rendered Jinja2 templates inheriting from `base.html` (and zone layouts), styled with Bootstrap 5 and Bootstrap Icons.
- **Interactive enhancements** (search, filters, multi-step forms, health calculators, tracking, admin modals): jQuery AJAX calls to JSON endpoints under `/api/v1/...`.
- **OpenAPI docs:** Generated automatically at `/docs` and `/redoc` in development; restricted or disabled in production.

---

## 4. Project Structure

This layout matches the initialized repository folders under `app/`:

```text
Curevita_Research/
├── app/
│   ├── main.py              # FastAPI app factory, middleware, exception handlers, router registration
│   ├── core/                # config, database, security, csrf, rate_limit, logging, exceptions
│   ├── dependencies/        # db session, current user, session validation, require_role/permission
│   ├── models/              # SQLAlchemy 2.x ORM models + TimestampMixin + SoftDeleteMixin
│   ├── schemas/             # Pydantic v2 schemas (common, auth, users, cms, events, awards, ...)
│   ├── repositories/        # Data access layer per entity group + base repository + FTS5 helpers
│   ├── services/            # Domain & shared services (auth, cms, events, awards, files, pdf, ...)
│   ├── views/               # HTML page rendering (Jinja2 templates & redirects)
│   │   ├── public/          # pages, about, lab, internships, publishing, journals, events, awards, ...
│   │   ├── auth.py          # login, register, verify-email, forgot/reset password, admin login
│   │   ├── user_dashboard.py   # /dashboard/... (A06–A15)
│   │   └── admin_dashboard.py  # /admin/... (ADM02–ADM27, excl. ADM12)
│   ├── api/                 # JSON API endpoints only
│   │   ├── v1/              # versioned REST endpoints under /api/v1/...
│   │   └── system.py        # /health, /robots.txt, /sitemap.xml
│   ├── templates/
│   │   ├── base.html
│   │   ├── components/      # header, footer, nav, cards, pagination, filters, alerts, macros
│   │   ├── public/
│   │   ├── auth/
│   │   ├── user/
│   │   ├── admin/
│   │   └── errors/          # 403.html, 404.html, 500.html
│   └── static/
│       ├── css/             # base.css, components.css, admin.css, pages/
│       ├── js/              # common.js, forms.js, pages/
│       ├── images/
│       ├── documents/
│       └── favicon/
├── migrations/              # Alembic env.py (render_as_batch=True) & versions/
├── tests/                   # unit/, integration/, api/, ui/, security/
├── docs/                    # Documentation set
├── db/                      # Local SQLite database directory (gitignored)
└── uploads/                 # Local uploaded files (gitignored)
```

### 4.1 Domain coverage map

| Domain | Responsibility | Pages / Admin covered |
|---|---|---|
| `auth` | Register, login, OTP verification, password reset, server-side sessions, admin login | A01–A05, ADM01 |
| `users` | Profile (ORCID), dashboard overview, documents, notifications, support tickets | A06–A15, ADM03 |
| `cms` | Pages, sections, banners, dynamic menus, news, testimonials, contact, SEO, settings | P01, P02, P10, P14, P75–P76, ADM04–ADM06, ADM18, ADM24, ADM26 |
| `laboratory` | Service catalog, enquiries, quotations, sample info | P03, P18–P24, ADM09 |
| `internships` | Programs, batches, enrollments, assessments, results, certificates & verification | P04, P25–P31, ADM08 |
| `publications` | Writing services, packages (info pricing), 6-section enquiry, book registration, books (manual ISBN/DOI), author spotlight | P05, P32–P44, P53, ADM10, ADM13 |
| `journals` | Lightweight **reference entries & direct external links** to `curevitajournals.com` | P06, P45–P46 (ref/redirect); P47–P52 (external links); ADM11 *(no ADM12)* |
| `events` | Conferences, workshops, webinars, seminars, FDPs, registrations, abstracts, papers, speakers, gallery, certificates | P07, P54–P64, ADM07 |
| `awards` | Awards, categories, subject tracks, honorary doctorate, nominations, tracking, winners | P08, P65–P74, ADM14, ADM15 |
| `applications` | Configurable Application Framework and Apply Now directory | P09 + shared workflows |
| `payment_records` | Informational fee definitions & **manual offline payment verification** (`pending`/`paid`/`waived`) | P62 info, P72 info, A11, ADM22 |
| `collaboration` | Academic, hospital, lab, industry collaborations, MoU requests & tiers | P12, P84–P90, ADM16 |
| `curevita_help` | Career/research/internship listings, institutional directory, promotional plan enquiries | P11, P77–P83 |
| `affiliate` | Earn with Curevita programs, referral codes, tracking, commissions, manual payout requests | P13, P91–P97, ADM17 |
| `shop` | Product catalog, categories, recommendations, external marketplace links | P15, ADM19 |
| `incubator` | Six verticals, stages, startups, founders, projects, mentors, milestones, funding & IP metadata | P16, P98–P106, ADM20 |
| `health_facilities` | Free events, open-access links, BMI/BMR/TDEE/WHR/body-fat calculators, wellbeing & lifestyle audit, PDF report | P17, P107–P117, ADM21 |

---

## 5. Shared Platform Services

```mermaid
flowchart TB
    EV[events] --> PAY[Manual Payment Records]
    AW[awards] --> PAY
    IN[internships] --> PAY
    PU[publications] --> PAY
    EV --> APP[Application Framework]
    AW --> APP
    IN --> APP
    CO[collaboration] --> APP
    INC[incubator] --> APP
    AFF[affiliate] --> PAY
    APP --> FILE[File Service - Local Disk]
    APP --> NOTIF[Notification Service - BackgroundTasks]
    PAY --> NOTIF
    PAY --> AUDIT[Audit Log Service]
    EV --> PDF[PDF Service]
    IN --> PDF
    HLT[health_facilities] --> PDF
```

### 5.1 Application Framework

A single configurable workflow engine backing internships, award nominations, honorary doctorates, collaboration requests, incubator applications, event registrations, and affiliate program enrollments.

- **Form definitions** stored in SQLite (`application_forms`, `form_fields`).
- **Applications** store structured answers as `JSON` text alongside indexed metadata (`user_id`, `form_id`, `status`, `reference_no`, `submitted_at`).
- **Status workflow:** `draft → submitted → under_review → approved | rejected | needs_changes → completed` (plus `withdrawn`).
- **Hooks:** optional informational fee record creation, document verification, admin review, notification triggers, and audit logging.
- Powers **Apply Now** (P09) and **My Applications** (A08, A09). Research paper submission is **not** a form — it links directly to `curevitajournals.com`.

### 5.2 Event Management Service

Single data model for conferences, workshops, webinars, seminars and FDPs (`event_type` discriminator), covering schedules, speakers, registrations, abstract/paper submissions, participant lists, gallery items, and event certificates.

### 5.3 Publishing & Journal Reference Service

- **Publishing:** Writing/editing services, packages (informational fees), 6-section enquiry form, book publication registration, and published books catalog with **manually entered ISBN/DOI** and purchase links.
- **Journal References:** Stores only metadata and verified direct external URLs (`home`, `submission`, `author_guidelines`, `peer_review`, `published_articles`, `editorial_board`) for `FHIMA` (`/fhim/`), `FERI` (`/feri/`), `CRIN` (`/crin/`), `CIBDI` (`/cibdi/`), and `FAAI` (`/faai/`). Admins edit links in ADM11 without code changes. No manuscript workflow, reviewer assignment, or article hosting exists here.

### 5.4 Manual Payment Record Service (No Gateway)

Replaces any payment gateway integration:

- Events, awards, programs, publishing packages, and institutional memberships expose informational fee fields (`fee_amount`, `fee_currency`, `fee_note`).
- When an application/registration carries a fee, a `payment_records` row is created with status `pending`.
- Users pay offline/externally (bank transfer, UPI, or institutional PO) using official instructions displayed on the site.
- Authorized admins (`admin` / `super_admin`) update the status to `paid` or `waived`, enter a `reference_note` (e.g., transaction ID / date / method), and optionally upload or generate a receipt PDF.
- Every status transition is recorded in the append-only `audit_logs` table and triggers a user notification email.

### 5.5 Notification Service

- Email (SMTP via FastAPI `BackgroundTasks`) + in-app `notifications` table.
- Admin-managed HTML/text templates (ADM23), auto-escaped against injection and header-injection stripped.
- Triggered by domain events (`auth.otp`, `application.submitted`, `application.status_changed`, `payment_record.updated`, `certificate.issued`, etc.).

### 5.6 File Service (Local Disk)

- Single entry point for all uploads and downloads (`POST /api/v1/files`, `GET /api/v1/files/{id}`).
- Validates **extension + MIME type + magic bytes** and enforces per-form size limits (default max 20 MB).
- Stores files under random UUID filenames outside the web root (`./uploads/` locally, `/var/lib/curevita/uploads/` in production), partitioned by `YYYY/MM/`.
- Serves downloads exclusively through permission-checked routes with `Content-Disposition: attachment` and safe `Content-Type`.
- Records metadata (`original_name`, `stored_name`, `mime_type`, `size_bytes`, `sha256`, `purpose`, `uploaded_by`) in the `files` table.

### 5.7 PDF Service

Generates certificates, payment receipts/acknowledgements, unified health reports, and admin PDF exports from HTML/Jinja2 templates (e.g., WeasyPrint or ReportLab). Certificates include a unique verification code (`CRN-CERT-YYYY-XXXXXX`) and QR/link pointing to P31 (`/certificates/verify/{code}`).

### 5.8 Search Service (SQLite FTS5)

Global search across **books, events, news, and programs** (plus optional opportunities/shop listings) using SQLite **FTS5** virtual tables kept synchronized via triggers. All user queries are sanitized and passed as bound parameters to prevent FTS5 syntax injection.

---

## 6. Data Architecture (SQLite)

### 6.1 Connection and pragma configuration

Every SQLAlchemy SQLite connection executes:

```sql
PRAGMA journal_mode=WAL;      -- concurrent readers alongside a single writer
PRAGMA foreign_keys=ON;       -- enforce FK constraints (off by default in SQLite)
PRAGMA busy_timeout=5000;     -- wait up to 5s on transient write locks
PRAGMA synchronous=NORMAL;    -- safe & fast durability paired with WAL
```

### 6.2 Schema conventions

- **Migrations:** Alembic configured with `render_as_batch=True` so column/constraint alterations work cleanly on SQLite.
- **Primary keys:** Integer `AUTOINCREMENT` (or `INTEGER PRIMARY KEY`) internally, paired with human-readable unique codes (`reference_no`, `certificate_no`) or UUIDs for externally exposed identifiers where enumeration risk exists.
- **Common mixins:** `created_at`, `updated_at` (UTC ISO-8601), plus `deleted_at` soft delete on business/audit-relevant tables.
- **JSON storage:** SQLAlchemy `JSON` column type (stored as TEXT in SQLite) for dynamic form answers and structured metadata.
- **Detailed design:** Complete column lists, indexes, FTS5 definitions, and retention rules are maintained in [DATABASE.md](DATABASE.md).

### 6.3 Core entity groups

| Group | Main tables |
|---|---|
| Identity & access | `users`, `roles`, `permissions`, `user_roles`, `role_permissions`, `sessions`, `otp_tokens`, `password_reset_tokens` |
| CMS | `pages`, `page_sections`, `banners`, `menus`, `menu_items`, `news_categories`, `news`, `testimonials`, `leadership_members`, `achievements`, `site_settings`, `seo_meta`, `newsletter_subscribers`, `contact_messages` |
| Applications | `application_forms`, `form_fields`, `applications`, `application_documents`, `application_status_history` |
| Laboratory | `lab_services`, `lab_enquiries`, `quotations` |
| Education | `programs`, `batches`, `enrollments`, `assessments`, `assessment_results`, `certificates` |
| Publishing & Books | `publication_services`, `publication_packages`, `publishing_enquiries`, `book_registrations`, `authors`, `books` |
| Journals (links only) | `journal_references` *(no issues, articles, editorial_members, manuscripts, or reviews tables)* |
| Events | `events`, `event_sessions`, `speakers`, `event_registrations`, `event_submissions`, `gallery_items` |
| Awards | `awards`, `award_categories`, `nominations`, `nominees`, `award_winners` |
| Payment Records | `payment_records` *(manual status + reference_note; no gateway transactions/refunds tables)* |
| Collaboration & Help | `collaboration_enquiries`, `opportunities`, `institutions`, `membership_plans`, `advertisement_enquiries` |
| Affiliate (Level 3) | `affiliates`, `referral_codes`, `referrals`, `commissions`, `payout_requests` |
| Shop | `product_categories`, `products` |
| Incubator | `startups`, `founders`, `incubator_projects`, `mentors`, `mentor_assignments`, `milestones` |
| Health (Level 3) | `health_assessment_results` *(saved only with explicit user consent)* |
| Platform | `files`, `notifications`, `email_templates`, `support_tickets`, `ticket_replies`, `audit_logs` |

---

## 7. Authentication, Authorization and Security

### 7.1 Authentication (Resolved: Server-Side Session Cookies)

- **Mechanism:** Opaque cryptographically random session ID stored hashed in the SQLite `sessions` table, sent in a browser cookie named `curevita_session`.
- **Cookie flags:** `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure=True` in production (HTTPS).
- **Lifecycle:** Session ID rotated on login/privilege change; idle timeout **60 minutes**, absolute timeout **24 hours**; logout deletes/invalidates the row server-side.
- **Passwords:** Hashed with **Argon2id** (or bcrypt fallback); minimum 10 characters; generic error messages to avoid user enumeration.
- **Email OTP (A03):** 6 digits, 10-minute expiry, single use, max 5 attempts, resend throttled.
- **Password reset (A04/A05):** Random single-use token, 30-minute expiry, stored hashed.
- **Admin login (ADM01):** Dedicated login route with stricter rate limits. Optional TOTP 2FA is in the backlog.

### 7.2 Authorization (RBAC)

| Role | Access scope |
|---|---|
| `super_admin` | Full access including `site_settings`, role assignments, and read-only `audit_logs` |
| `admin` | Platform operations, user activation, manual payment record verification, affiliate payouts, reports |
| `editor` | CMS, news, banners, events, programs, lab, publishing, books, awards setup, testimonials, contact/tickets |
| `reviewer` | Review applications and award nominations (assigned/permitted) |
| `user` | Own profile, applications, submissions, payment records, certificates, documents, notifications, tickets |

Enforced exclusively on the server via FastAPI dependencies (`require_role`, `require_permission`) plus strict ownership checks on `/me/*` and `/files/*`. Accessing another user's private record returns `404 Not Found` to avoid existence disclosure.

### 7.3 Security controls

Summary of controls (full requirements in [SECURITY.md](../SECURITY.md)):
CSRF tokens on all browser state-changing requests, Nginx `limit_req` + in-memory app rate limiting, Pydantic validation, ORM/parameterized SQL + FTS5 sanitization, Jinja2 autoescape + HTML allow-list sanitization for rich text, upload magic-byte verification outside web root, security headers (CSP, HSTS, X-Frame-Options, X-Content-Type-Options, Referrer-Policy), `0600` permissions on SQLite files, and append-only audit logging.

---

## 8. Key Workflows

### 8.1 Application with manual offline fee verification

```mermaid
sequenceDiagram
    actor U as User
    participant R as Router
    participant A as Application Service
    participant P as Payment Record Service
    participant N as Notification Service
    actor AD as Admin

    U->>R: Submit application + documents
    R->>A: Validate & save (status: submitted)
    A->>P: Create payment_record (status: pending, fee info)
    A->>N: Send acknowledgement + offline payment instructions
    U-->>AD: Pays externally (bank transfer / UPI / PO)
    AD->>P: Mark paid / waived + reference_note
    P->>N: Notify user (payment verified)
    P->>AD: Audit log recorded
    AD->>A: Review, verify documents, approve or reject
    A->>N: Send decision email
    U->>R: Track status in User Dashboard
```

### 8.2 External journal redirection

1. User visits **Books & Journals** (`/journals`) or a journal reference page (`/journals/{code}`).
2. Curevita reads the journal summary and verified URLs from `journal_references` (SQLite, managed via ADM11).
3. Action buttons (**Visit Journal**, **Submit Manuscript**, **Author Guidelines**, **Peer Review**, **Published Articles**, **Editorial Board**) open the target URL on `https://curevitajournals.com/...` in a new tab with `rel="noopener noreferrer"`.

### 8.3 Certificate generation and verification

1. Admin finalizes batch results or event attendance.
2. PDF Service generates a certificate with unique `certificate_no` and QR/URL pointing to `/certificates/verify/{certificate_no}`.
3. User downloads the PDF from **My Certificates** (A12) via the permission-checked file route.
4. Anyone can verify authenticity publicly on P31 (returns validity, holder name, program, issue date — no private details).

### 8.4 Referral and commission (Earn with Curevita — Level 3)

1. Candidate registers and admin approves affiliate enrollment.
2. Unique referral code is generated.
3. `?ref=CODE` is captured on registration/application forms and attributed to the affiliate.
4. Commission is calculated when an admin manually marks the referred `payment_record` as `paid`.
5. Affiliate requests payout; admin approves and records payout completion manually.

---

## 9. Frontend Architecture

| Aspect | Approach |
|---|---|
| Templating | Jinja2 with `base.html` and zone layouts (public, auth, user dashboard, admin dashboard) |
| Components | Reusable partials & macros: header, footer, dynamic nav, cards, tables, pagination, filters, alerts, modals |
| Styling | Bootstrap 5 + Bootstrap Icons + `base.css`, `components.css`, `admin.css`, per-page CSS in `static/css/pages/` |
| Scripts | `common.js` (CSRF AJAX setup, toasts, confirmation modals, form helpers) + per-page JS in `static/js/pages/` |
| Navigation | Database-driven `primary`, `secondary`, and `utility` menus via template context processor |
| Responsiveness | Mobile-first grids, collapsible nav/sidebars, horizontal-scroll tables on narrow screens |
| SEO | Per-page meta tags, Open Graph, canonical URLs, generated `sitemap.xml` and `robots.txt` |
| Accessibility | Semantic HTML5 landmarks, labels, keyboard navigation, focus states, WCAG AA contrast |

Wireframes for key layouts are documented in [WIREFRAMES.md](WIREFRAMES.md).

### 9.1 Route zones

| Zone | Prefix | Access |
|---|---|---|
| Public HTML | `/` | Anonymous |
| Authentication HTML | `/auth/...` | Anonymous / authenticated |
| User Dashboard HTML | `/dashboard/...` | Role: `user` (authenticated) |
| Admin Dashboard HTML | `/admin/...` | `reviewer`, `editor`, `admin`, `super_admin` |
| JSON API | `/api/v1/...` | Per-endpoint rules |

Complete route inventory is maintained in [ROUTES.md](ROUTES.md).

---

## 10. Background Processing

| Task | Trigger | Implementation |
|---|---|---|
| Transactional emails & OTPs | Registration, password reset, enquiries, status/payment updates | FastAPI `BackgroundTasks` |
| PDF generation | Certificates, receipts, health reports, exports | FastAPI `BackgroundTasks` (or synchronous download when small) |
| Maintenance jobs | Event reminders, expired session/OTP cleanup, SQLite backup | OS `cron` invoking management CLI scripts |

*(No Redis or external worker queue. `NotificationService` abstracts delivery so a durable queue can be introduced later if volume demands it.)*

---

## 11. Caching and Performance

- Nginx serves `/static/` with long `Cache-Control` headers and gzip/brotli compression.
- Rarely changing data (navigation menus, `site_settings`, journal reference links) cached in-process with simple TTL/version invalidation on admin edits.
- Explicit SQLite indexes on foreign keys, status columns, slugs, and filter/sort columns; FTS5 virtual tables for text search.
- Pagination enforced on every list endpoint (default 20, max 100); avoid N+1 queries using `selectinload`/`joinedload`.
- Keep SQLite write transactions short and keep Gunicorn worker count modest (2–4 workers) to avoid `SQLITE_BUSY` contention.
- Lazy-load images and optimize static media sizes.

---

## 12. Deployment Architecture (No Docker)

```mermaid
flowchart LR
    DEV[Developer] --> GIT[Git Repository]
    GIT -->|Manual pull / deploy script| SRV[Linux VPS / Server]

    subgraph SRV[Production Host]
        NG[Nginx<br/>TLS, static, limit_req] --> GU[Gunicorn + Uvicorn workers<br/>systemd service, non-root]
        GU --> SQLITE[(/var/lib/curevita/db/curevita.db<br/>mode 0600, WAL)]
        GU --> UPL[(/var/lib/curevita/uploads/<br/>mode 0700)]
        CRON[cron] -->|daily .backup / VACUUM INTO| BKP[(Encrypted Off-Server Backups)]
        CRON --> UPL
    end
```

| Environment | Purpose | Notes |
|---|---|---|
| Local / Development | Developer machines | Python venv, `uvicorn --reload`, `./db/curevita.db`, `DEBUG=true` |
| Staging *(optional)* | Pre-release verification | Separate server or path with non-production data and TLS |
| Production | Live `https://curevita.org` | Gunicorn + Uvicorn under `systemd`, Nginx TLS, `DEBUG=false`, automated backups |

### 12.1 Operational requirements

- **Migrations:** Take a SQLite backup before running `alembic upgrade head`.
- **Backups:** Daily `sqlite3 .backup` (or `VACUUM INTO`) + uploads archive, stored encrypted off-server; restore tested periodically.
- **Monitoring:** `/health` endpoint (verifies app + quick `SELECT 1` DB check), uptime monitor, rotated structured logs with request IDs.
- **Hardening:** `systemd` flags (`NoNewPrivileges=true`, `ProtectSystem=strict`, `PrivateTmp=true`, scoped `ReadWritePaths`), non-root user, firewall allowing 80/443 + restricted SSH.

---

## 13. Testing Strategy (Summary)

| Level | Tools | Focus |
|---|---|---|
| Unit | Pytest | Services, utilities, validators, health calculators |
| Integration | Pytest + temp SQLite DB | Repositories, migrations, Application Framework, FTS5 search |
| API | HTTPX / `TestClient` | `/api/v1` contracts, auth, RBAC, IDOR (`404`), CSRF |
| UI / E2E | Browser-based tests | Register → OTP → login, Apply Now, event registration, nomination, admin manual payment |
| Security | Automated + manual review | Access control, upload magic bytes, XSS/SQLi/FTS5 escaping, rate limits, headers |
| Performance | Load tests | Listings, search, uploads, SQLite WAL write concurrency |
| External links | Scripted check | Verify all `curevitajournals.com` URLs return HTTP 200 |

Full details are maintained in [TESTING.md](TESTING.md).

---

## 14. Architectural Decisions Log (ADR)

| ID | Decision | Status | Rationale |
|---|---|---|---|
| ADR-01 | Modular monolith | Accepted | Lean, low operational cost, clear layering |
| ADR-02 | Server-rendered Jinja2 + Bootstrap 5 + jQuery | Accepted | Fast delivery, strong SEO, matches team stack |
| ADR-03 | **SQLite** (local & production) with WAL, FK, FTS5 | Accepted | Eliminates DB server ops; sufficient for projected traffic; upgradeable to PostgreSQL later |
| ADR-04 | **External journals** at `curevitajournals.com` | Accepted | Avoids duplicating manuscript, peer-review, and article hosting |
| ADR-05 | **No payment gateway**; manual payment records | Accepted | Lower compliance/integration scope; offline/external fee collection verified by admins |
| ADR-06 | **No Docker, no CI pipeline, no Redis/worker queue** | Accepted | Direct `systemd` + Gunicorn + Nginx + `BackgroundTasks` + `cron` keeps hosting simple |
| ADR-07 | **Server-side session cookies** (`curevita_session`) | Accepted | Simple revocation on logout, `HttpOnly`/`Secure`/`SameSite=Lax`, no token-in-localStorage XSS risk |
| ADR-08 | **Local disk file storage** outside web root | Accepted | Matches single-host deployment; permission-checked downloads; UUID filenames |
| ADR-09 | **Manual DOI/ISBN entry** for books | Accepted | No agency API dependency required; editors enter issued ISBN/DOI in ADM13 |
| ADR-10 | **Consent-first health data** (stateless by default) | Accepted | Calculators run without storing PII; saved only if logged-in user explicitly consents |
| ADR-11 | **Shared Application Framework & Event module** | Accepted | Eliminates duplicated form/workflow/event code across modules |
| ADR-12 | **Data retention schedule** defined per data class | Accepted | Balances auditability, legal compliance, and data minimization (see [DATABASE.md](DATABASE.md)) |

### 14.1 Future scale-up triggers (Out of current scope)

- Move from SQLite → PostgreSQL if sustained concurrent writes cause frequent `503`/`SQLITE_BUSY` errors.
- Add S3-compatible object storage if disk usage or multi-host scaling requires shared storage.
- Introduce Redis + worker queue if email/PDF retry durability becomes critical.
- Add a payment gateway (hosted checkout + signed webhooks) only if business chooses online collection.

---

## 15. Related Documents

| Document | Purpose |
|---|---|
| [../README.md](../README.md) | Setup, configuration and overview |
| [SCOPE.md](SCOPE.md) | Finalized project scope, delivery levels, verified journal URLs |
| [SRS.md](SRS.md) | Functional & non-functional requirements |
| [DATABASE.md](DATABASE.md) | SQLite schema, ERD, FTS5, retention & backup strategy |
| [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | JSON API (`/api/v1`) specifications |
| [ROUTES.md](ROUTES.md) | HTML page routes & external link mappings |
| [WIREFRAMES.md](WIREFRAMES.md) | Key UI wireframes (public, auth, user, admin) |
| [TESTING.md](TESTING.md) | Testing strategy & release gates |
| [../SECURITY.md](../SECURITY.md) | Security requirements & vulnerability policy |
| [../CONTRIBUTING.md](../CONTRIBUTING.md) | Development guidelines |
