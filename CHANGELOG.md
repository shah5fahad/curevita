# Changelog – Curevita Research Platform

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Added (Phase 1 – Setup)
- Git repository initialized on `main` branch (branching strategy documented in `CONTRIBUTING.md`) with `.gitignore` covering `.env`, `*.db*`, `db/`, `uploads/`, caches, and logs.
- Complete project directory scaffold: `app/` (`core`, `dependencies`, `models`, `repositories`, `schemas`, `services`, `scripts`, `routers/{public,auth,user,admin,api}`, `templates/`, `static/`), `migrations/versions/`, `tests/{unit,integration,api,security,ui}`, `db/`, `uploads/`.
- `requirements.txt` with pinned versions (SQLAlchemy 2.x, Alembic, FastAPI, Pydantic v2, Jinja2, Argon2id, `nh3`, WeasyPrint, Pytest, `ruff`, `black`, Linux-only markers for `gunicorn`/`python-magic`).
- `.env.example` and typed Pydantic v2 settings module in `app/core/config.py` with production safety checks, SQLite path resolution, and directory creation helper.
- `pyproject.toml` (`ruff`, `black`, `pytest` configuration) and optional `.pre-commit-config.yaml`.

### Added (Phase 1 – Database / SQLite)
- `app/core/database.py`: SQLAlchemy 2.x engine/session factory for SQLite (`check_same_thread=False`, `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`, `synchronous=NORMAL`, `temp_store=MEMORY`), `get_db()` dependency (re-exported in `app/dependencies/database.py`), and `check_db_connection()`.
- `app/models/base.py`: Declarative `Base` with deterministic Alembic constraint naming convention, `IDMixin`, `TimestampMixin`, `SoftDeleteMixin`, `BaseModel`, and `SoftDeleteBaseModel`.
- `app/models/identity.py` & `app/models/settings.py`: Foundation models (`roles`, `permissions`, `role_permissions`, `users`, `user_roles`, `site_settings`, `journal_references`).
- `alembic.ini` & `migrations/`: Alembic initialized with `render_as_batch=True` for SQLite; first migration `a91e9bb261e8_initial_identity_and_settings.py` generated and applied to `db/curevita.db`.
- `app/scripts/seed.py`: Idempotent seed script for roles, permissions, role mappings, `site_settings`, five verified `journal_references` (incl. FHIMA/`fhim`), and env-driven `super_admin` creation (Argon2id hash).
- `tests/integration/test_database_setup.py`: Verifies pragmas, FK enforcement, soft-delete mixin, idempotent seeding, and full migration upgrade/downgrade/upgrade cycle.

### Added (Phase 1 – Core App)
- `app/core/logging.py`: Structured console logging with `contextvars`-backed `RequestIDFilter`.
- `app/core/exceptions.py` & `app/templates/errors/{403,404,500}.html`: Typed `AppError` hierarchy and unified HTML/JSON error handlers (including SQLite busy/locked → `503 unavailable` and safe `500` responses with no leaked internals).
- `app/core/middleware.py`: `RequestIDMiddleware`, `SecurityHeadersMiddleware` (CSP, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy, prod HSTS), `InMemoryRateLimiter` + `RateLimitMiddleware` (`429` + `Retry-After`), double-submit signed `CSRFMiddleware` (header & form field), and `AuditHookMiddleware`.
- `app/routers/system.py`: `/health` endpoint verifying application and SQLite connectivity.
- `app/main.py`: FastAPI `create_app()` factory with lifespan, LIFO middleware stack, `TrustedHostMiddleware` (prod), exception handlers, static mount, and env-gated docs exposure.
- `tests/api/test_core_app.py`: Tests covering `/health`, request IDs, security headers/HSTS, JSON & HTML error pages, CSRF enforcement, rate limiting, and audit hook dispatch.

### Added (Phase 1 – Authentication and RBAC)
- `app/models/identity.py` & migration `080105b04f56_add_auth_sessions_otp_and_reset_tokens.py`: Added `sessions`, `otp_tokens`, and `password_reset_tokens` tables plus role/permission helpers on `User`.
- `app/core/security.py`: Argon2id hashing/rehash, password policy validation, CSPRNG session/reset/OTP generators, keyed HMAC-SHA256 token hashing, open-redirect-safe `safe_next_url()`, and cookie helpers.
- `app/schemas/auth.py`, `app/repositories/auth.py`, `app/services/auth_service.py`: Layered auth flows (register A02, email OTP A03 with 5-attempt cap & resend throttling, login A01 with lockout & session rotation, ADM01 staff login, logout, forgot/reset password A04–A05, change password, idle/absolute session timeouts).
- `app/core/dependencies.py` (re-exported in `app/dependencies/auth.py`): `get_current_session`, `get_current_user`, `get_optional_user`, `require_login_redirect`, `require_role`, `require_permission`, and IDOR-safe `assert_owner_or_role` (returns `404`).
- `app/routers/api/auth.py` & `app/routers/auth/routes.py` + standalone templates in `app/templates/auth/` and `app/templates/admin/login.html`.
- `tests/api/test_auth_and_rbac.py`: Covers full auth/OTP/reset/logout lifecycle, ADM01 enforcement, RBAC & IDOR `404`, account lockout, OTP resend throttle, session expiry, and open-redirect protection.

### Added (Phase 1 – Templates and Static Assets)
- `app/core/templates.py`: Autoescaped Jinja2 engine with `render_template()`, dynamic `primary`/`secondary`/`utility` navigation fallback, and verified external journal links.
- `app/templates/base.html` + zone layouts: `public/base_public.html`, `auth/base_auth.html`, `user/base_user.html`, `admin/base_admin.html` (no ADM12 link; mobile offcanvas drawers).
- `app/templates/components/`: `_header.html`, `_nav.html`, `_footer.html`, `_breadcrumbs.html`, `_alerts.html`, `_card.html`, `_pagination.html`, `_filters.html`, `_forms.html`, `_external_link.html`, `_status_badge.html`.
- `app/static/css/base.css`, `app/static/css/components.css`, `app/static/js/common.js` (auto CSRF headers for jQuery AJAX & `fetch`, toast helper, double-submit guard, confirm & copy helpers).
- SRI-pinned Bootstrap 5.3.3, Bootstrap Icons 1.11.3, and jQuery 3.7.1 CDN integration; migrated auth and error pages onto shared layouts.
- `tests/integration/test_templates_and_assets.py`: Verifies static assets, SRI tags, all 4 zone layouts, component macros, FHIMA `/fhim/home` footer link, and zero ADM12 links.

### Added (Phase 1 – Shared Services)
- `app/models/platform.py` & migration `e481e6b26198_add_platform_files_notifications_emails_.py`: Added `files`, `notifications`, `email_templates`, and append-only `audit_logs` tables.
- `app/services/file_service.py`: Reusable upload/download validation service (no standalone `/api/v1/files` endpoints yet) with filename sanitization, extension allow-list, size limits (`413`), pure-Python magic-byte verification (`415`), UUID disk storage outside web root, IDOR-safe `404` access checks, and soft delete.
- `app/services/notification_service.py`: Sandboxed autoescaped Jinja2 email template rendering (DB override + built-in fallback), CR/LF header-injection protection, SMTP/safe dev-noop transport, `BackgroundTasks` queueing, and in-app notification helpers.
- `app/services/audit_service.py`: Append-only `AuditService` with recursive secret redaction, paginated query helper (ADM27), and `make_audit_hook()` middleware adapter wired in `app/main.py`.
- `app/scripts/seed.py`: Seeds starter `email_templates` idempotently.
- `tests/integration/test_shared_services.py`: Covers upload validation/magic bytes/size/IDOR, notification template escaping & `BackgroundTasks` delivery, in-app notifications, and audit secret redaction.

### Changed (Architecture Refactor – Views vs. API Separation)
- Separated HTML page rendering (`app/views/`) from JSON API endpoints (`app/api/`), replacing `app/routers/`:
  - `app/routers/auth/routes.py` → `app/views/auth.py` (with `app/views/public/` ready for Phase 2)
  - `app/routers/api/auth.py` → `app/api/v1/auth.py`
  - `app/routers/system.py` → `app/api/system.py`
- Updated `app/main.py`, `README.md`, `docs/ARCHITECTURE.md`, `docs/ROUTES.md`, `docs/SRS.md`, and `CONTRIBUTING.md` to reflect `views/api → services → repositories → models`.

### Added (Phase 2 – CMS Foundation)
- `app/models/cms.py` & migration `46b787aae72a_add_cms_foundation_tables.py`: Added `pages`, `page_sections`, `banners`, `menus`, `menu_items`, `news_categories`, `news`, `testimonials`, `seo_meta`, `newsletter_subscribers`, and `contact_messages` tables (reusing existing `site_settings` & `journal_references`).
- `app/core/sanitize.py`, `app/schemas/cms.py`, `app/repositories/cms.py`, `app/services/cms_service.py`: Rich-HTML allow-list sanitizer (`nh3` with stdlib fallback), DB-driven navigation builder, public settings parser, journal link serializer, SEO/OG metadata merger, dynamic sitemap builder, honeypot-protected contact storage, and idempotent newsletter subscription.
- Database-driven navigation, public site settings, footer journal links, canonical URL, `noindex`, and Open Graph tags wired into `app/core/templates.py` and `app/templates/base.html`.
- `app/api/system.py`: Added dynamic `/sitemap.xml` and `/robots.txt`.
- `app/views/public/contact.py`, `app/templates/public/contact.html`, and `app/api/v1/public.py`: Contact Us HTML page/form and public JSON endpoints (`/site/settings`, `/navigation`, `/banners`, `/pages/{slug}`, `/journals`, `/journals/{code}`, `/contact`, `/newsletter/subscribe`).
- `app/scripts/seed.py`: Seeds default menus, menu items, news categories, and starter SEO metadata idempotently.
- `tests/integration/test_cms_foundation.py`: Covers seeding, dynamic DB navigation, HTML sanitization, SEO/OG tags, sitemap XML, robots.txt, journal API, contact storage + honeypot drop, and newsletter idempotency.

### Added (Phase 2 – Core Pages: P01, P02, P10/P75–P76, P14)
- `app/models/cms.py` & migration `741b8d9f5e97_add_leadership_members_and_achievements.py`: Added `leadership_members` and `achievements` tables for About Us (P02).
- `app/repositories/cms.py` & `app/services/cms_service.py`: Added paginated/filtered news queries, approved-only testimonials queries, grouped leadership & achievements loaders, and homepage aggregation (`get_home_data()`).
- `app/views/public/pages.py` & templates (`public/home.html`, `public/about.html`, `public/news/list.html`, `public/news/detail.html`, `public/testimonials.html`): Delivered Home (P01), About Us (P02), News & Notifications with search/filter/pagination/sharing/secure attachment downloads (P10/P75–P76), Testimonials (P14), and newsletter form POST fallback.
- `app/api/v1/public.py`: Added `/home`, `/news`, `/news/categories`, `/news/{slug}`, `/testimonials`, `/about/leadership`, and `/about/achievements`.
- `app/scripts/seed.py`: Seeds starter placeholder banner, achievements, leadership profiles, published news, and approved testimonials idempotently.
- `tests/integration/test_phase2_pages.py`: Verifies P01/P02/P10/P75–P76/P14 HTML & JSON endpoints, newsletter submit, news draft isolation, XSS sanitization, attachment downloads via `FileService`, and approved-only testimonials.

### Added (Phase 2 – R&D and Laboratory: P03, P18–P24)
- `app/models/laboratory.py` & migration `a4b1e4a72471_add_laboratory_services_enquiries_.py`: Added `lab_services`, `lab_enquiries`, and `quotations` tables.
- `app/schemas/laboratory.py`, `app/repositories/laboratory.py`, `app/services/laboratory_service.py`: Catalog filtering, enquiry/quotation submission with `FileService` document validation/storage, `CRN-LAB-YYYY-NNNNN` reference generation, and tracking with issued quotation summaries.
- `app/views/public/laboratory.py` & templates (`public/laboratory/{index,detail,enquiry,track}.html`): Service catalog (P03), all 6 service detail pages (P18–P23), multipart enquiry form with upload & honeypot (P24), and public tracking page.
- `app/api/v1/laboratory.py`: Added `/api/v1/lab/{categories,services,services/{slug},enquiries,enquiries/track}` and `/api/v1/me/lab-enquiries`.
- `app/scripts/seed.py`: Seeds all 6 canonical R&D and Laboratory services idempotently.
- `tests/integration/test_laboratory.py`: Verifies catalog/detail pages, spoofed-upload rejection (`415`), valid upload persistence, tracking + wrong-email isolation (`404`), quotation display, and `/api/v1/me/lab-enquiries`.

### Added (Phase 2 – Internships & Certifications: P04, P25–P31)
- `app/models/education.py` & migration `f1176ae7b2bf_add_education_programs_batches_apps_.py`: Added `programs`, `batches`, `program_applications`, and `certificates` tables.
- `app/schemas/education.py`, `app/repositories/education.py`, `app/services/education_service.py`: Deterministic eligibility checking (qualification rank + discipline rules), `FileService`-backed CV uploads, `CRN-INT-YYYY-NNNNN` applications, and public-safe P31 certificate verification.
- `app/views/public/programs.py` & templates (`public/programs/{index,detail,apply}.html`, `public/certificates/verify.html`): Listings for all 5 program types (P04, P25–P29), detail page with interactive eligibility checker, multipart application form (P30), and certificate verification page (P31).
- `app/api/v1/education.py`: Added `/api/v1/programs`, `/api/v1/programs/{slug}`, `/api/v1/programs/{program_id}/eligibility-check`, and `/api/v1/certificates/verify/{certificate_no}`.
- `app/scripts/seed.py`: Seeds 5 starter programs (all 5 types), sample batches, and 1 sample verifiable certificate (`CRN-CERT-2026-000001`) idempotently.
- `tests/integration/test_education.py`: Verifies all program views, eligibility checks (HTML + API), multipart CV application, valid/revoked/missing certificate verification.

### Added (Phase 2 – Collaboration: P12, P84–P90)
- `app/models/collaboration.py` & migration `76a20279fe77_add_collaboration_enquiries.py`: Added `collaboration_enquiries` table.
- `app/schemas/collaboration.py`, `app/repositories/collaboration.py`, `app/services/collaboration_service.py`: Collaboration category details (`academic`, `hospital`, `laboratory`, `industry`, `mou`), 4 MoU tiers, `FileService`-backed document uploads, `CRN-COL-YYYY-NNNNN` references, and tracking.
- `app/views/public/collaboration.py` & templates (`public/collaboration/{index,detail,mou,enquiry,track}.html`): Delivered P12, P84–P90 HTML views + public tracking.
- `app/api/v1/collaboration.py`: Added `/api/v1/collaboration`, `/api/v1/collaboration/{category_key}`, `/api/v1/collaboration/enquiries`, and `/api/v1/collaboration/enquiries/track`.
- `tests/integration/test_collaboration.py`: Verifies all category/MoU pages, multipart LoI PDF upload, tracking, and wrong-email isolation (`404`).

### Added (Phase 2 – Global Features: FTS5 Search, Newsletter, Basic Admin CMS)
- `migrations/versions/c4d8e2f1a903_add_fts5_search_index.py`: Created unified SQLite FTS5 `search_index` virtual table (`porter unicode61`), `AFTER INSERT`/`UPDATE`/`DELETE` sync triggers for `news` (published) and `programs` (open), and initial backfill.
- `app/repositories/search.py`, `app/services/search_service.py`, `app/views/public/search.py`, `app/templates/public/search.html`: Safe operator-stripped FTS5 query builder, HTML-stripped autoescaped excerpts, content-type facets & pagination, `noindex` SEO meta, and `GET /api/v1/search`.
- Newsletter polish: Added `unsubscribe_newsletter()` in `app/services/cms_service.py`, `POST /api/v1/newsletter/unsubscribe`, `GET/POST /newsletter/unsubscribe` + `app/templates/public/newsletter_unsubscribe.html`, and invalid-email redirect feedback (`?newsletter_error=1#newsletter`).
- `app/services/admin_cms_service.py`, `app/views/admin/cms.py`, `app/templates/admin/{dashboard,content,banners,news,testimonials,contact,newsletter}.html`: Basic RBAC-guarded (`cms.manage` / `STAFF_ROLES`) admin screens for ADM02 overview + FTS5 rebuild, ADM04 pages & navigation menus, ADM05 banners, ADM06 news & categories, ADM18 testimonials moderation, ADM24 contact inbox, and newsletter subscribers with formula-safe CSV export; all mutations audit-logged.
- `tests/integration/test_global_features.py`: Verifies FTS5 query sanitization, backfill/triggers/rebuild, search HTML & JSON endpoints, newsletter subscribe/unsubscribe flows, admin RBAC, CMS CRUD, testimonial approval, contact updates, CSV formula protection, and audit log recording.

### Added (Phase 3 – Writing and Publishing: P05, P32–P44)
- `app/models/publishing.py` & migration `6120c6f1037f_add_publishing_tables.py`: Added `publication_services`, `publication_packages`, `authors`, `publishing_enquiries`, and `book_registrations` tables.
- `migrations/env.py`: Added `_include_object()` filter excluding SQLite FTS5 `search_index` / `search_index_*` shadow tables from autogenerate diffs.
- `app/schemas/publishing.py`, `app/repositories/publishing.py`, `app/services/publishing_service.py`: Catalog, informational pricing packages, author spotlight, 6-section P42 enquiry workflow with `FileService` upload (`CRN-PUB-YYYY-NNNNN`), auth-gated P43 book registration (`CRN-BKR-YYYY-NNNNN`), and unified reference+email tracking.
- `app/views/public/publishing.py` & templates (`public/publishing/{index,service,packages,authors,guidelines,enquiry,book_registration,track}.html`): Delivered P05, P32–P44 HTML pages.
- `app/api/v1/publishing.py`: Added `/api/v1/publishing/{services,services/{slug},packages,authors,enquiries,enquiries/track,book-registrations}` and `/api/v1/me/{publishing-enquiries,book-registrations}`.
- `app/scripts/seed.py`: Seeds 8 canonical publishing services (P32–P39), 4 informational packages (P40), and 3 placeholder spotlight authors idempotently.
- `tests/integration/test_publishing.py`: Verifies all pages/APIs, 6-section enquiry + upload + honeypot + declaration guard, spoofed file rejection (`415`), auth-gated book registration, tracking isolation (`404`), and `/api/v1/me/*` endpoints.

### Added (Phase 3 – Journals Reference Links & Books Catalog: P06, P45–P53)
- `app/models/publishing.py` & migration `fa4eda477271_add_books_catalog_and_fts_triggers.py`: Added `books` and `book_authors` tables plus SQLite FTS5 `search_index` sync triggers (`books_ai_search`, `books_au_search`, `books_ad_search`). Updated `SearchRepository.rebuild_from_sources()` to index published books.
- `app/repositories/publishing.py` & `app/services/publishing_service.py`: Added published book catalog filtering, detail serialization with manual ISBN/DOI and `https://`-only purchase links. Wired `latest_books` into `CMSService.get_home_data()` and book entries into `sitemap.xml`.
- `app/views/public/journals_books.py` & templates (`public/journals/{index,detail}.html`, `public/books/{list,detail}.html`): Delivered P06/P45 journal directory, P46 lightweight journal reference pages with verified direct external links (P47–P52, `fhim` for FHIMA, `target="_blank" rel="noopener noreferrer"`), and P53 published books catalog & detail pages.
- `app/api/v1/publishing.py`: Added `GET /api/v1/books` and `GET /api/v1/books/{slug}`.
- `app/services/admin_cms_service.py`, `app/views/admin/cms.py`, `app/templates/admin/journals.html`: Added ADM11 `/admin/journals` editor (requires `journals.manage`, enforces `https://`, audit-logged) so admins can edit `curevitajournals.com` URLs without code changes.
- `app/scripts/seed.py`: Seeds 2 placeholder published books linked to seeded authors for P53 & Home showcase.
- `tests/integration/test_journals_and_books.py`: Verifies P06/P45–P52 journal pages & verified FHIMA `fhim` links, `rel="noopener noreferrer"`, ADM11 edit + `https://` validation + RBAC, P53 books catalog/detail/API, Home showcase, and FTS5 book search sync.

### Added (Phase 4 – Shared Building Blocks)
- `app/models/applications.py`, `app/models/payments.py` & migration `aff0729a4a1f_add_application_framework_and_payment_.py`: Added `application_forms`, `form_fields`, `applications`, `application_documents`, append-only `application_status_history`, and non-hard-deletable `payment_records`. Added `fee_note` on `programs` (restoring SQLite FTS5 triggers after batch table recreate) and nullable `application_id` FKs on `program_applications`, `collaboration_enquiries`, `publishing_enquiries`, and `book_registrations`.
- `app/schemas/applications.py`, `app/services/application_service.py`, `app/services/payment_service.py`, `app/api/v1/applications.py`: Configurable form validation, explicit status transition workflow with append-only history & audit logging, manual offline payment ledger requiring `reference_note` when moving to `paid`/`waived`, plus `/api/v1/{forms,applications,me/applications,me/payments,admin/applications/*/status,admin/payments}`.
- Integrated `education_service.py`, `collaboration_service.py`, and `publishing_service.py` to link submissions into the unified `Application` engine (plus documents, history, and auto-created `pending` `PaymentRecord` for paid programs) without breaking existing routes or reference numbers.
- `app/templates/components/_fee_info.html`: Reusable informational-only fee display macro.
- `app/views/admin/cms.py` & `app/templates/admin/payments.html`: Delivered ADM22 `/admin/payments` manual ledger UI (requires `payments.verify`, audit-logged).
- `app/scripts/seed.py`: Seeds configurable `ApplicationForm` + `FormField` definitions (`internship`, `collaboration`, `publishing_enquiry`, `book_registration`).
- `tests/integration/test_phase4_shared_blocks.py`: Verifies seeded forms, dynamic validation, auth-gated submission, workflow transitions & history, module integration (internship + auto pending payment, collaboration, publishing), ADM22 manual payment RBAC + mandatory `reference_note`, audit logging, and FTS5 `programs` trigger restoration.

### Added (Phase 4 – Events & Conferences: P07, P54–P64)
- `app/models/events.py` & migration `3ebf97512fb9_add_events_module_and_fts_triggers.py`: Added `events`, `event_sessions`, `speakers`, `event_registrations`, `event_submissions`, and `gallery_items` tables plus SQLite FTS5 `search_index` triggers (`events_ai_search`, `events_au_search`, `events_ad_search`). Updated `SearchRepository.rebuild_from_sources()` to index public events.
- `app/schemas/events.py`, `app/repositories/events.py`, `app/services/events_service.py`: Public event filtering, detail serialization, auth-gated P58 registration linked to Application Framework + auto `pending` `PaymentRecord` for paid events, P59–P61 abstract/paper/speaker submissions with `FileService` uploads, P64 gallery, and ADM07 participant attendance + P63 verifiable event certificate issuance (`CRN-CERT-YYYY-NNNNNN`).
- `app/views/public/events.py`, `app/api/v1/events.py`, `app/templates/public/events/{list,detail,register,submit,gallery}.html`: Delivered `/events`, `/events/workshops`, `/events/webinars`, `/events/gallery`, `/events/{slug}`, `/events/{slug}/{register,abstract,paper,speaker}`, plus `/api/v1/events*` and `/api/v1/me/event-{registrations,submissions}`.
- `app/views/admin/cms.py` & `app/templates/admin/events.html`: Delivered ADM07 `/admin/events` participant management, attendance toggle, submissions list, and event certificate issuance (requires `events.manage`, audit-logged).
- Wired `upcoming_events` into `CMSService.get_home_data()` and public events into `sitemap.xml`.
- `app/scripts/seed.py`: Seeds `event_registration` `ApplicationForm` and 3 starter events (conference, workshop, free webinar) with session, speaker, and gallery placeholder.
- `tests/integration/test_events.py`: Verifies directories/detail/gallery, Home & sitemap, FTS5 search sync, auth redirect, P58 registration + Application link + pending Payment, duplicate guard (`409`), P59–P61 submissions + PDF upload, and ADM07 attendance + P63 certificate verification.

### Added (Phase 4 – Awards & Nominations: P08, P65–P74)
- `app/models/awards.py` & migration `a31068ffa060_add_awards_and_nominations_tables.py`: Added `awards`, `award_categories`, `nominations` (`CRN-NOM-YYYY-NNNNN`), and `award_winners` tables.
- `app/schemas/awards.py`, `app/repositories/awards.py`, `app/services/awards_service.py`: Award catalog, categories/tracks, honorary doctorate, auth-gated individual/institutional nominations with `FileService` dossier uploads (`purpose="application"`), Application Framework linking (`award_nomination`), auto `pending` `PaymentRecord` for paid awards, public ref+email tracking (`404` isolation), and published winners filtering.
- `app/views/public/awards.py`, `app/api/v1/awards.py`, `app/templates/public/awards/{index,categories,honorary,detail,nominate,track,winners}.html`: Delivered P08, P65–P74 HTML pages and `/api/v1/awards*` + `/api/v1/me/nominations`.
- Added `/awards/{slug}` entries to `sitemap.xml` and seeded `award_nomination` form + 3 starter awards + categories + 2 placeholder winners in `app/scripts/seed.py`.
- `tests/integration/test_awards.py`: Verifies all pages/APIs, honorary doctorate, auth redirect, nomination + upload + Application link + pending Payment, tracking isolation (`404`), winners filter, and sitemap.

### Added (Phase 4 – Apply Now Hub: P09)
- `app/views/public/apply.py` & templates (`public/apply/{index,form}.html`): Delivered centralized `/apply` directory with module filters, external Research Paper Submission card pointing to `https://curevitajournals.com/login` (`target="_blank" rel="noopener noreferrer"`), and dynamic `/apply/{form_key}` renderer driven by `ApplicationForm`/`FormField` with login redirect-back, `FileService` uploads, validation, honeypot, and unified `CRN-APP-*` persistence.
- `tests/integration/test_apply_hub.py`: Verifies `/apply`, module filtering, outbound journal submission link, auth redirect-back for login-gated forms, required field validation, dynamic multipart submit + PDF upload, and `404` on unknown form keys.

### Added (Phase 5 – User Dashboard A06 Overview)
- `app/services/dashboard_service.py`: User-scoped KPI aggregator (applications, pending applications, submissions/enquiries, event registrations, nominations, pending offline payments, valid certificates, documents, unread alerts) + merged recent activity timeline & latest notifications.
- `app/views/user/dashboard.py`, `app/templates/user/dashboard.html`, `app/api/v1/dashboard.py`: Delivered auth-gated `GET /dashboard` (redirects anonymous visitors to `/auth/login?next=%2Fdashboard`) and `GET /api/v1/me/dashboard` with external `curevitajournals.com/login` reminder.
- `tests/integration/test_user_dashboard_overview.py`: Verifies login redirect, `401` API guard, accurate KPI counts, recent activity, notifications, and strict cross-user isolation.

### Added (Phase 5 – User Dashboard A07 My Profile)
- `app/schemas/dashboard.py`: Added `ProfileUpdateRequest` with ORCID format validation (accepts bare ID or `https://orcid.org/...` URI).
- `app/services/dashboard_service.py`, `app/views/user/dashboard.py`, `app/api/v1/dashboard.py`, `app/templates/user/profile.html`: Delivered auth-gated `GET/POST /dashboard/profile` and `GET/PATCH /api/v1/me/profile` updating personal & academic fields only (never privileged columns) with audit logging.
- `tests/integration/test_user_profile.py`: Verifies auth redirect, `401` API guard, valid/invalid ORCID validation, full-URL normalization, mass-assignment safety, and audit logging.

### Added (Phase 5 – User Dashboard A08 / A09 My Applications)
- `app/services/dashboard_service.py`: Added `list_user_applications()` (filtered by `status` and `form_key`) and `get_user_application_detail()` (answers, attached documents with filenames, linked manual payment summary, and append-only status timeline; `404` on cross-user access).
- `app/views/user/dashboard.py` & templates (`user/applications/{list,detail}.html`): Delivered `/dashboard/applications`, `/dashboard/applications/{id}`, and IDOR-safe `/dashboard/documents/{file_id}/download` backed by `FileService.get_download_target()`.
- `tests/integration/test_user_applications.py`: Verifies auth redirect, list filters, detail view with answers/documents/payment/timeline, owner download (`200`), and strict IDOR isolation (`404` for other users).

### Added (Phase 5 – User Dashboard A10 My Submissions)
- `app/services/dashboard_service.py`, `app/views/user/dashboard.py`, `app/templates/user/submissions.html`: Delivered `/dashboard/submissions` displaying user-scoped event abstracts/papers/speakers, writing & publishing enquiries, and book registrations, with an external link reminder that journal manuscripts are tracked on `curevitajournals.com`.
- `tests/integration/test_user_submissions.py`: Verifies auth redirect, all three submission sections, external link with `rel="noopener noreferrer"`, and cross-user isolation.

### Added (Phase 5 – User Dashboard A11 My Payments)
- `app/services/dashboard_service.py`, `app/views/user/dashboard.py`, `app/templates/user/payments.html`: Delivered `/dashboard/payments` showing user-scoped fee records, status summary counts (`pending`/`paid`/`waived`), verification reference notes, optional receipt download links, and offline payment notice.
- `tests/integration/test_user_payments.py`: Verifies auth redirect, status filtering, reference note visibility, and cross-user isolation.

### Added (Phase 5 – User Dashboard A12 My Certificates)
- `app/services/dashboard_service.py`, `app/views/user/dashboard.py`, `app/templates/user/certificates.html`: Delivered `/dashboard/certificates` and IDOR-safe `/dashboard/certificates/{id}/download` (serves uploaded PDF via `FileService` or an autoescaped standalone printable HTML certificate fallback).
- `tests/integration/test_user_certificates.py`: Verifies auth redirect, certificate listing, XSS-safe download (`200`, `attachment`), and cross-user isolation (`404`).

### Added (Phase 5 – User Dashboard A13 My Documents)
- `app/services/dashboard_service.py`, `app/views/user/dashboard.py`, `app/templates/user/documents.html`: Delivered `/dashboard/documents` with validated upload (`FileService.save_upload()`), secure download, and IDOR-safe soft delete (`FileService.soft_delete()`).
- `tests/integration/test_user_documents.py`: Verifies auth redirect, PDF upload, spoofed file rejection (`415`), download (`200`), soft delete, and cross-user isolation (`404`).

### Added (Phase 5 – User Dashboard A14 Notifications)
- `app/models/platform.py` & migration: Added `notification_preferences` table (`email_application_alerts`, `email_event_alerts`, `email_newsletter`).
- `app/services/dashboard_service.py`, `app/views/user/dashboard.py`, `app/templates/user/notifications.html`: Delivered `/dashboard/notifications` with unread filter, mark-read & mark-all-read actions (IDOR-safe `404`), and email preference toggles.
- `tests/integration/test_user_notifications.py`: Verifies auth redirect, unread filtering, mark read/all read, preference persistence, and cross-user isolation (`404`).

### Added (Phase 5 – User Dashboard A15 Support Tickets)
- `app/models/support.py` & migration: Added `support_tickets` (`CRN-TKT-YYYY-NNNNN`) and `support_messages` tables.
- `app/services/dashboard_service.py`, `app/views/user/dashboard.py`, `app/templates/user/support/{list,detail}.html`: Delivered `/dashboard/support` and `/dashboard/support/{id}` with ticket creation, threaded replies, close action, closed-ticket reply guard (`400`), and strict IDOR isolation (`404`).
- `tests/integration/test_user_support.py`: Verifies auth redirect, create/reply/close flow, closed-ticket rejection, and cross-user isolation (`404`).

### Added (Phase 5 – User Dashboard Event & Internship Registration Views)
- `app/services/dashboard_service.py`, `app/views/user/dashboard.py`, `app/templates/user/registrations.html`, `app/templates/user/base_user.html`: Delivered `/dashboard/registrations` showing user-scoped event registrations and internship/training applications with attendance, eligibility, and certificate verification links.
- `tests/integration/test_user_registrations.py`: Verifies auth redirect, both sections rendered, and cross-user isolation.

### Added (Phase 5 – User Dashboard Award Nomination Views)
- `app/services/dashboard_service.py`, `app/views/user/dashboard.py`, `app/templates/user/nominations.html`, `app/templates/user/base_user.html`, `app/templates/user/dashboard.html`: Delivered `/dashboard/nominations` showing user-scoped award nominations with category, nominee type, document count, and linked application detail.
- `tests/integration/test_user_nominations.py`: Verifies auth redirect, nomination listing, and cross-user isolation.

### Planned
- Phase 6 – Admin Dashboard & Management (`ADM02–ADM27`, excluding removed `ADM12`).

---

## [0.1.0] - 2026-12-23

### Added (Phase 0 – Planning and Documentation)
- `docs/SCOPE.md`: Finalized v2 project scope, Level 1/2/3 delivery priorities, explicitly out-of-scope items, resolved Phase 0 decisions (session cookies, local disk storage, manual DOI/ISBN, offline fee collection + manual admin verification, data retention schedule), and **live-verified** `curevitajournals.com` URLs for all five journals (catching FHIMA's live slug `/fhim/`).
- `docs/SRS.md`: Full Software Requirements Specification covering functional requirements per module, user roles, non-functional requirements, external interfaces, and traceability.
- `docs/DATABASE.md`: SQLite 3 database design (WAL, FK, `busy_timeout`, FTS5 virtual table + sanitization rules), Mermaid ERD, full table definitions across all domains, retention schedule, seed plan, and hot backup procedure.
- `docs/ROUTES.md`: Complete HTML route inventory (`P01–P117`, `A01–A15`, `ADM01–ADM27` excl. removed `ADM12`), system endpoints, and outbound journal links.
- `docs/WIREFRAMES.md`: Structural wireframes and layout system for Public, Auth, User Dashboard, and Admin Dashboard interfaces, plus reusable component checklist.
- `docs/TESTING.md`: Testing strategy covering unit, temp-SQLite integration, API, UI/E2E, security/IDOR/OWASP, SQLite WAL concurrency, external link checks, and pre-release gates.
- `CONTRIBUTING.md`: Branching strategy, dev setup, code style (`ruff`/`black`), layering & v2 scope rules, SQLite/Alembic rules, security PR checklist, and commit conventions.
- `CHANGELOG.md`: Initial changelog established.

### Changed
- `README.md`: Updated from v1 draft to v2 baseline (SQLite, external journals with verified URLs, no payment gateway, no Docker/CI/Redis, accurate `app/` folder layout, updated docs links).
- `docs/ARCHITECTURE.md`: Updated from v1 draft to v2 baseline (SQLite WAL/FTS5 diagrams & tiers, manual payment record flow, external journal redirection, `BackgroundTasks` + `cron`, non-Docker `systemd`/Gunicorn/Nginx deployment, finalized ADR-01 through ADR-12).
- `docs/API_DOCUMENTATION.md`: Updated FHIMA example links to verified live `curevitajournals.com/fhim/...` URLs.
- `docs/TODO.md`: Updated Phase 0 checkboxes and progress overview.

### Existing Baseline (Prior to 2026-12-23)
- `docs/API_DOCUMENTATION.md` (Draft v1.0, v2-aligned JSON API spec)
- `SECURITY.md` (Draft v1.0, v2-aligned vulnerability policy & security requirements)
- `docs/project_details.md`, `docs/project_development_plan.md`, `docs/draft website (Curevita.org ).pdf` (reference inputs)
