# Software Requirements Specification (SRS) – Curevita Research

**Project:** Curevita Research Platform (<https://curevita.org>)
**Version:** v2.0 (Phase 0 Baseline)
**Last Updated:** 2026-12-23
**Stack:** Python 3.11+ · FastAPI · SQLAlchemy 2.x · Alembic · SQLite 3 (WAL + FTS5) · Jinja2 · Bootstrap 5 · jQuery

> **Scope Alignment:** Requirements reflect v2 decisions documented in [SCOPE.md](SCOPE.md): SQLite in local & production, journals hosted externally on `curevitajournals.com` (links only), offline/external fees recorded manually by admins (no payment gateway), server-side session cookies, local disk file storage, and direct non-Docker deployment.

---

## 1. Introduction

### 1.1 Purpose
This Software Requirements Specification (SRS) defines the functional requirements (FR), non-functional requirements (NFR), user classes, external interfaces, and acceptance criteria for the Curevita Research web platform.

### 1.2 Scope
The system delivers three integrated interfaces from a single FastAPI modular monolith:
1. **Public Website** (`/`): Informational modules, catalogs, directories, enquiry/application submission, and free educational tools.
2. **User Dashboard** (`/dashboard/...`): Self-service account area for tracking applications, event/publishing submissions, manual payment records, certificates, documents, notifications, and support tickets.
3. **Admin Dashboard** (`/admin/...`): Role-based management portal for CMS, operations, manual payment verification, journal reference links, reports, settings, and audit logs.

### 1.3 Definitions & Abbreviations

| Term | Meaning |
|---|---|
| CRIAO | Curevita Research Innovative Autonomous Organization |
| CBAT-TBI | Translational Technology Business Incubator |
| FTS5 | SQLite Full-Text Search version 5 virtual table module |
| FDP | Faculty Development Program |
| MoU | Memorandum of Understanding |
| OTP | One-Time Password (6-digit email verification code) |
| RBAC | Role-Based Access Control |
| WAL | SQLite Write-Ahead Logging mode |
| IDOR | Insecure Direct Object Reference |

---

## 2. Overall Description

### 2.1 User Classes & Roles

| Role | Description | Key Capabilities |
|---|---|---|
| `anonymous` | Public visitor | Browse public pages, search, download open resources, submit public enquiries/contact/newsletter, use stateless health calculators, verify certificates |
| `user` | Registered verified user | All public access plus Apply Now submissions, event registrations/abstracts, nominations, personal dashboard (A06–A15), opt-in health result saving, affiliate portal (if approved) |
| `reviewer` | Application/nomination reviewer | Access assigned/permitted applications and award nominations in `/admin`, verify documents, recommend/approve/reject/request changes |
| `editor` | Content & operations editor | Manage CMS pages, banners, menus, news, testimonials, events, programs, lab services, publishing, books (manual ISBN/DOI), awards setup, contact/tickets, free resources, shop, incubator |
| `admin` | Platform administrator | All `editor` & `reviewer` permissions plus user management (non-super), manual payment record verification (`pending`/`paid`/`waived`), affiliate payouts, certificate revocation, email templates, reports |
| `super_admin` | System owner | Full unrestricted access including role assignments, `site_settings` (incl. `journals_site_url`), and read-only `audit_logs` |

### 2.2 Operating Environment
- **Server:** Linux host running Python 3.11+ venv, Gunicorn + Uvicorn workers (`systemd`), Nginx reverse proxy with TLS 1.2+.
- **Database:** Single local SQLite 3 file (WAL mode, FK enabled, `busy_timeout=5000`, FTS5).
- **Clients:** Modern evergreen desktop, tablet, and mobile browsers (Chrome, Firefox, Safari, Edge) with responsive viewports (360px–1920px).
- **External Dependencies:** SMTP server (transactional email/OTP) and `https://curevitajournals.com` (external journal site).

### 2.3 Design Constraints
- Single SQLite file requires modest Gunicorn worker count (2–4) and short write transactions; no multi-host network-filesystem SQLite mounting.
- No Docker, Redis, Celery, or external payment gateway.
- Uploads must reside on local disk outside the web root and be served only through FastAPI permission checks.
- All external links to `curevitajournals.com` must include `target="_blank" rel="noopener noreferrer"`.

---

## 3. Functional Requirements

Priority labels match [SCOPE.md](SCOPE.md): **L1** (Essential), **L2** (High), **L3** (Advanced).

### 3.1 Authentication & RBAC (`auth`) — L1

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-AUTH-01 | Users can register (A02) with full name, email, mobile, password (min 10 chars), country, organization, and terms acceptance. | Account created with `email_verified=false`; password hashed with Argon2id; 6-digit OTP queued via `BackgroundTasks`. |
| FR-AUTH-02 | Email OTP verification (A03). | OTP expires in 10 min, single-use, max 5 failed attempts, resend throttled (3/10 min). Valid OTP sets `email_verified=true`. |
| FR-AUTH-03 | User login (A01) and separate admin login (ADM01). | Valid credentials create a hashed server-side session row and set `curevita_session` cookie (`HttpOnly`, `SameSite=Lax`, `Secure` in prod). Session ID rotated on login. Generic error on failure. |
| FR-AUTH-04 | Logout invalidates the session server-side and clears the cookie. | Subsequent requests with the old cookie receive `401`. |
| FR-AUTH-05 | Forgot/reset password (A04, A05). | `forgot-password` always returns generic success (no enumeration). Reset token is random, stored hashed, 30-min expiry, single-use; resets invalidate active sessions. |
| FR-AUTH-06 | Server-side RBAC and ownership enforcement. | Unauthorized roles receive `403`; accessing another user's private resource returns `404`. |
| FR-AUTH-07 | Session expiration. | Sessions expire after 60 min idle or 24 h absolute timeout. |

### 3.2 CMS, Site Foundation & Search (`cms`) — L1

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-CMS-01 | Dynamic database-driven menus (`primary`, `secondary`, `utility`) rendered on all public pages. | Editing menus in ADM04 updates site navigation without code deployment. |
| FR-CMS-02 | Editable pages, sections, hero banners, leadership profiles, achievements, and site settings. | Rich HTML sanitized via allow-list on save and render; inactive/scheduled banners hidden automatically. |
| FR-CMS-03 | News & Notifications (P10, P75–P76). | List with category filter, FTS5 search, date filter, pagination; detail view with attachments and share links. |
| FR-CMS-04 | Testimonials (P14). | Public displays only `approved` items; filter by category; featured flag supported. |
| FR-CMS-05 | Contact Us & Newsletter subscription. | Validated forms saved to SQLite with honeypot/rate limiting; admin receives notification and manages enquiries in ADM24. |
| FR-CMS-06 | SEO & Discovery. | Per-page `<title>`, meta description, canonical URL, Open Graph tags, dynamic `/sitemap.xml`, and `/robots.txt`. |
| FR-CMS-07 | Global Search using SQLite FTS5. | Searches across `books`, `events`, `news`, and `programs` (plus optional `opportunities`/`products`). Search input sanitized against FTS5 syntax errors/injection. |

### 3.3 R&D and Laboratory (`laboratory`) — L1

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-LAB-01 | Service catalog & detail pages across P18–P23 categories. | Displays technical specs, sample requirements, and enquiry CTA. |
| FR-LAB-02 | Lab service enquiry & quotation form (P24) with file upload. | Validates inputs & uploads, assigns `CRN-LAB-YYYY-NNNNN`, sends acknowledgement email. |
| FR-LAB-03 | Public enquiry tracking by `reference_no` + `email`. | Returns status and quotation summary without leaking private internal notes. |
| FR-LAB-04 | Admin management (ADM09). | Editors manage services, update status (`new`/`in_progress`/`quoted`/`resolved`/`closed`), and attach quotations. |

### 3.4 Internships, Training & Certifications (`internships`) — L1

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-INT-01 | Program catalog & detail pages (P25–P29): internship, training, certification, FDP, assessment. | Displays eligibility, duration, batches, informational fee, and instructions. |
| FR-INT-02 | Eligibility checker & application submission (P30). | Validates criteria; authenticated registration runs via Application Framework. |
| FR-INT-03 | Batch, enrollment, assessment & result management (ADM08). | Admin tracks cohorts and records assessment results. |
| FR-INT-04 | Certificate issuance & public verification (P31). | Generates PDF with unique `certificate_no` (`CRN-CERT-YYYY-NNNNNN`) and QR link. `/certificates/verify/{code}` confirms validity, holder name, program, and issue date (or `404` if invalid; `revoked` clearly flagged). |

### 3.5 Writing, Publishing & Books (`publications`) — L1

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-PUB-01 | Writing/editing/publishing service pages (P32–P39, P44) and packages (P40). | Displays package inclusions and informational pricing (no checkout). |
| FR-PUB-02 | 6-section Writing & Publishing Enquiry form (P42) with document uploads. | Validates all 6 sections (applicant, services, research details, additional requirements, uploads, digital declaration) and assigns `CRN-PUB-YYYY-NNNNN`. |
| FR-PUB-03 | Book Publication Registration (P43) and Author Spotlight (P41). | Authenticated users submit book applications; public browses featured authors. |
| FR-PUB-04 | Published Books catalog (P53) with **manual ISBN/DOI** entry (ADM13). | Supports search/filter by category and author; displays ISBN, DOI, cover, and purchase links. |

### 3.6 Journals – External Reference Links Only (`journals`) — L1

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-JRN-01 | Journal directory (P06/P45) and lightweight detail/reference pages (P46). | Lists `FHIMA`, `FERI`, `CRIN`, `CIBDI`, `FAAI` with name, scope summary, and verified direct links to `curevitajournals.com`. |
| FR-JRN-02 | Direct outbound links for P47–P52 (submission, guidelines, peer review, articles, editorial board). | All links open in a new tab with `target="_blank" rel="noopener noreferrer"`. |
| FR-JRN-03 | Admin link management (ADM11). | Admins update descriptions and URLs without code edits; validates URL scheme is `https://`. |
| FR-JRN-04 | Explicit exclusion of manuscript/article features. | No internal manuscript upload, peer-review workflow, article storage, or ADM12 route exists. |

### 3.7 Application Framework & Apply Now (`applications`) — L1

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-APP-01 | Database-driven form definitions (`application_forms`, `form_fields`). | Forms define sections, field types, validation rules, required documents, login requirement, and optional fee metadata. |
| FR-APP-02 | Centralized Apply Now directory (P09). | Displays all application categories; redirects unauthenticated users through login with validated same-site `next` URL; research paper entry links directly to `curevitajournals.com`. |
| FR-APP-03 | Draft, attach documents, submit, and withdraw lifecycle. | Status transitions follow `draft → submitted → under_review → approved | rejected | needs_changes → completed` (or `withdrawn`). Required fields & documents validated on submit. |
| FR-APP-04 | Immutable status history & notifications. | Every transition logs actor, timestamp, old/new status, and note; triggers email/in-app notification. |
| FR-APP-05 | Unique reference number generation. | Format `CRN-<MOD>-<YYYY>-<NNNNN>` generated safely inside a transaction. |

### 3.8 Conferences & Events (`events`) — L1

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-EVT-01 | Unified event model supporting `conference`, `workshop`, `webinar`, `seminar`, `fdp`. | Directory filters by type, scope (`national`/`international`), status (`upcoming`/`past`), date, and search. |
| FR-EVT-02 | Event registration (P58), fee info (P62), abstract submission (P59), paper submission (P60), speaker application (P61). | Authenticated submission via Application Framework; creates `pending` payment record when fee > 0. |
| FR-EVT-03 | Event gallery (P64) and certificates (P63). | Admins upload photos/video links and issue participation/speaker certificates. |

### 3.9 Awards & Nominations (`awards`) — L1

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-AWD-01 | Award directory, details, categories, subject tracks (P65–P68), and winners (P74). | Winners filtered by year/category; only published winners shown publicly. |
| FR-AWD-02 | Individual/institutional nomination (P70), honorary doctorate (P69), document upload (P71), fee info (P72). | Uses Application Framework; generates `CRN-AWD-YYYY-NNNNN`. |
| FR-AWD-03 | Nomination review (ADM15) and public tracking (P73). | Reviewers verify documents and approve/reject with reason; applicants track by ref + email or in dashboard. |

### 3.10 Manual Payment Records (`payment_records`) — L2

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-PAY-01 | Display informational fee amount, currency, and official offline payment instructions. | No card, UPI-PIN, or bank login credentials are ever collected by the platform. |
| FR-PAY-02 | Auto-create `pending` payment record for fee-bearing registrations/applications. | Polymorphic link to owning entity; visible to user in A11. |
| FR-PAY-03 | Admin manual verification (ADM22). | Only `admin` / `super_admin` may update status (`pending` → `paid` / `waived`); `reference_note` required when marking `paid` or `waived`. |
| FR-PAY-04 | Audit trail, receipt PDF & notification. | Status change writes to `audit_logs`, optionally generates acknowledgement/receipt PDF, and emails user. |

### 3.11 User Dashboard (`users`) — L2

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-USR-01 | Dashboard overview (A06). | Displays counts for applications, submissions, pending/paid fees, certificates, unread notifications, and recent activity. |
| FR-USR-02 | Profile management (A07) incl. ORCID and profile photo. | Re-encodes/validates photo; user cannot modify own roles or email verification status directly. |
| FR-USR-03 | Views for Applications (A08–A09), Submissions (A10), Payments (A11), Certificates (A12), Documents (A13), Notifications (A14). | Strictly scoped to `current_user.id`. Note: A10 covers event/publishing submissions only (journal manuscripts link to `curevitajournals.com`). |
| FR-USR-04 | Support tickets (A15). | Create ticket, view thread, reply, close; staff reply triggers notification. |

### 3.12 Admin Dashboard (`admin`) — L2

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-ADM-01 | Dashboard stats & charts (ADM02). | Shows counts across applications, enquiries, events, awards, users, and manual payment status breakdown. |
| FR-ADM-02 | Standardized CRUD pattern across ADM03–ADM26 (excl. ADM12). | List, search, filters, pagination, status toggle, soft delete, CSV/Excel/PDF export where applicable. |
| FR-ADM-03 | Email template management (ADM23) with safe preview & test send. | Validates placeholders; prevents header injection. |
| FR-ADM-04 | Audit log viewer (ADM27). | Read-only, filterable by actor, action, entity, date; `super_admin` only. |

### 3.13 Additional Business Modules — L2 / L3

| Module | Level | Key Requirements |
|---|---|---|
| **Collaboration & MoUs** (P12, P84–P90, ADM16) | L1/L2 | Category pages (academic, hospital, lab, industry, MoU tiers), enquiry form with uploads, tracking, admin review. |
| **CurevitaHelp** (P11, P77–P83) | L2 | Filterable career/fellowship/internship listings, institutional directory & listing submissions, promotional plans (info) & ad enquiries. |
| **Curevita Shop** (P15, ADM19) | L2 | Product catalog, categories, search, recommendations, external marketplace links (no cart/checkout). |
| **Technology Business Incubator** (P16, P98–P106, ADM20) | L2 | 6 verticals, 3 stages, mentorship, startup/founder application, project submission, milestone/funding/IP tracking, portfolio. |
| **Earn with Curevita** (P13, P91–P97, ADM17) | L3 | Program info, affiliate onboarding, referral code generation, `?ref=` attribution, commission calculation when admin marks referred `payment_record` as `paid`, earnings dashboard, manual payout requests. |

### 3.14 Free Facilities & Health Tools (`health_facilities`) — L3

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-HLT-01 | Free events (P108), open-access resources (P109, linking to `curevitajournals.com`), mentorship (P110). | Publicly accessible; zero fee. |
| FR-HLT-02 | Anthropometric calculators: BMI (P111), BMR & TDEE (P112, Mifflin-St Jeor), WHR (P113), Body Fat Estimator (P114). | Input bounds validated (height 50–250 cm, weight 2–500 kg, age 1–120); accurate formula outputs; educational disclaimer included in response & UI. |
| FR-HLT-03 | Wellbeing screening (P115) & Holistic Lifestyle Audit (P116). | Multi-section self-assessment scoring stress/mood/sleep/wellbeing and posture/Ayurvedic/routine/yoga/meditation suggestions. |
| FR-HLT-04 | Unified Health Report (P117) with one-click copy & PDF print/download. | Consolidates completed sections; prominently shows educational non-diagnostic disclaimer. |
| FR-HLT-05 | Privacy & consent. | **Stateless by default.** Saving results to `health_assessment_results` requires authenticated user + explicit consent checkbox. User can delete saved results anytime. Health data never sent to third-party analytics. |

---

## 4. Non-Functional Requirements (NFR)

| Category | ID | Requirement |
|---|---|---|
| **Performance** | NFR-01 | Standard SSR page responses < 300 ms p95 under normal load (warm cache); API list endpoints < 250 ms p95 with pagination. |
| **Concurrency** | NFR-02 | SQLite WAL + `busy_timeout=5000` handles concurrent readers seamlessly; transient lock failures return `503` with retry guidance. |
| **Security** | NFR-03 | Must satisfy all requirements in [../SECURITY.md](../SECURITY.md) (OWASP Top 10, CSRF, rate limits, Argon2id, upload magic-byte checks, CSP/HSTS, `0600` DB permissions, audit logs). |
| **Availability & Backup** | NFR-04 | Daily automated SQLite `.backup`/`VACUUM INTO` + uploads backup stored encrypted off-server; restore drill verified before launch. Target RPO ≤ 24 h, RTO ≤ 2 h. |
| **Accessibility** | NFR-05 | Semantic HTML5, labeled controls, keyboard focus order, alt text, WCAG 2.1 AA contrast target. |
| **Responsiveness** | NFR-06 | Usable without horizontal overflow on mobile (360px), tablet (768px), laptop (1280px), and desktop (1920px). |
| **Maintainability** | NFR-07 | Strict `views/api → services → repositories → models` layering; `ruff`/`black` formatting; reversible Alembic batch migrations. |
| **SEO** | NFR-08 | Clean URLs, meta/OG tags, canonical URLs, dynamic `sitemap.xml`, `robots.txt`. |
| **Privacy** | NFR-09 | Data minimization, retention policy enforced ([SCOPE.md](SCOPE.md#6-data-retention-policy)), user access/correction/deletion workflow, cookie notice. |
| **Observability** | NFR-10 | Structured logs with request IDs, `/health` endpoint (app + DB check), log rotation, zero secrets/PII in logs. |

---

## 5. External Interface Requirements

### 5.1 User Interfaces
Described structurally in [WIREFRAMES.md](WIREFRAMES.md) using Bootstrap 5, Bootstrap Icons, Jinja2, and jQuery.

### 5.2 Software / Network Interfaces
- **JSON API:** `/api/v1/...` specified in [API_DOCUMENTATION.md](API_DOCUMENTATION.md).
- **SMTP Email:** STARTTLS/TLS SMTP server for OTPs, password resets, enquiries, and status updates.
- **External Journals (`curevitajournals.com`):** Outbound HTTPS hyperlinks only — no credential sharing, no API sync, no iframe embedding.
- **External Marketplaces (Shop/Books):** Outbound HTTPS links with `rel="noopener noreferrer"`.

---

## 6. Traceability Matrix

| Source Document | Mapping |
|---|---|
| `docs/SCOPE.md` | Page IDs (`P01–P117`, `A01–A15`, `ADM01–ADM27`), v2 removals & delivery levels |
| `docs/DATABASE.md` | Tables, indexes, FTS5 virtual tables, retention periods |
| `docs/ROUTES.md` | Exact HTML route URLs for every page requirement |
| `docs/API_DOCUMENTATION.md` | Exact `/api/v1` JSON endpoints for every interactive flow |
| `docs/TESTING.md` | Verification method (unit, integration, API, UI, security, perf) |
| `SECURITY.md` | Detailed security controls for NFR-03 |
