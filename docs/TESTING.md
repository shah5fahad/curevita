# Testing Strategy – Curevita Research

**Project:** Curevita Research (<https://curevita.org>)
**Test Stack:** Pytest · HTTPX · FastAPI `TestClient` · Temporary **SQLite** DB · Browser E2E (Playwright/Selenium)
**Document Version:** v1.0 (Phase 0 Baseline)
**Last Updated:** 2026-12-23

> There is no automated CI pipeline in v2; all tests are run locally before merging and on the release candidate prior to deployment.

---

## 1. Objectives & Principles

- Verify functional correctness across all three interfaces (Public, User Dashboard, Admin Dashboard).
- Catch regressions early using fast, isolated, temporary SQLite databases (WAL + `foreign_keys=ON` enabled, matching production).
- Enforce security invariants (RBAC, IDOR returning `404`, CSRF, upload validation, FTS5 sanitization, rate limits).
- Confirm all outbound `curevitajournals.com` reference links resolve cleanly (`HTTP 200`).
- Test **no** production data or secrets inside fixtures; use deterministic factory/fake data only.

---

## 2. Test Pyramid & Scope

| Layer | Folder | Tools | Target Scope |
|---|---|---|---|
| **Unit** | `tests/unit/` | `pytest` | Services, validation rules, password/OTP helpers, CSRF, reference number generator, health calculators (BMI/BMR/TDEE/WHR/body fat), commission calculation, HTML/FTS5 sanitizers |
| **Integration** | `tests/integration/` | `pytest`, temp SQLite | SQLAlchemy repositories, Alembic `upgrade head` / `downgrade`, FTS5 triggers & search ranking, Application Framework transitions, manual payment record audit logging, local File Service |
| **API** | `tests/api/` | `TestClient` / `httpx` | Every `/api/v1` endpoint group: happy path, `422` validation, `401` unauthenticated, `403` wrong role / missing CSRF, `404` IDOR cross-user access, `429` rate limit |
| **UI / E2E** | `tests/ui/` | Playwright *(or Selenium)* | Critical journeys: register → OTP → login; Apply Now submission; event registration; award nomination; admin manual payment record verification; certificate verification (P31) |
| **Security** | `tests/security/` | `pytest` + manual checklist | OWASP Top 10 checks, upload magic-byte spoofing, path traversal, XSS (`|safe`/rich text), SQLi/FTS5 operator injection, open redirects (`next=`), session fixation/logout invalidation, security headers |
| **Performance** | `tests/perf/` *(manual/ad-hoc)* | Locust / `httpx` async script | Listing pagination, FTS5 search latency, concurrent readers + burst writers under SQLite WAL (`SQLITE_BUSY` behavior & `503` handling) |
| **External Links** | `tests/integration/test_journal_links.py` | `httpx` *(marked `@pytest.mark.external`)* | Verify all `journal_references` URLs on `curevitajournals.com` return HTTP 200 (especially FHIMA `/fhim/` slug) |

---

## 3. Directory Structure & Fixtures

```text
tests/
├── conftest.py              # temp SQLite engine (WAL+FK), db_session, app, client, user/admin auth fixtures, temp UPLOAD_DIR
├── unit/
│   ├── test_security.py
│   ├── test_health_calculators.py
│   ├── test_fts_sanitizer.py
│   └── test_affiliate_commissions.py
├── integration/
│   ├── test_migrations.py
│   ├── test_application_workflow.py
│   ├── test_payment_records.py
│   ├── test_file_service.py
│   └── test_journal_links.py
├── api/
│   ├── test_auth_api.py
│   ├── test_public_api.py
│   ├── test_user_dashboard_api.py
│   ├── test_admin_api.py
│   └── test_health_api.py
├── security/
│   ├── test_rbac_and_idor.py
│   ├── test_csrf.py
│   ├── test_uploads_abuse.py
│   └── test_headers_and_redirects.py
└── ui/
    └── test_critical_journeys.py
```

**Core fixture rules (`conftest.py`):**
- Create a fresh temp SQLite DB file (via `tmp_path`) rather than `:memory:` when testing WAL mode, multi-connection locking, or Alembic migrations.
- Override `UPLOAD_DIR` to `tmp_path / "uploads"` so tests never touch the workspace `./uploads/` folder.
- Use a fake/capturing email backend in `NotificationService` to inspect OTP codes and notification payloads without sending SMTP mail.
- Seed minimum roles (`super_admin`, `admin`, `editor`, `reviewer`, `user`) once per test module/session where safe.

---

## 4. Minimum Coverage Per Endpoint Group

Every new endpoint or workflow PR should verify:
1. **Success path** (expected HTTP status, response schema, DB side effect).
2. **Validation error** (`422` on missing/invalid/out-of-range input).
3. **Unauthenticated** (`401` on protected API, redirect to login on protected HTML).
4. **Wrong role** (`403` when a lower role calls an admin/reviewer route).
5. **Wrong owner / IDOR** (`404` when User A accesses User B's application, document, payment record, certificate, or ticket).
6. **CSRF enforcement** (`403` on state-changing browser request without valid `X-CSRF-Token` / form token).
7. **Audit log entry** (for admin mutations, role changes, and manual payment status updates).

---

## 5. Security Test Scenarios

| Area | Test Case |
|---|---|
| Authentication | Weak password rejected; generic error on bad email/password; OTP expires after 10 min & locks after 5 attempts; reset token single-use & expires in 30 min; logout invalidates server-side session |
| RBAC / IDOR | `user` blocked from `/admin/*`; `editor` blocked from `/admin/settings` and `/admin/audit-logs`; `admin` blocked from changing roles (`super_admin` only); cross-user file download returns `404` |
| File Uploads | Renamed `.php`/`.exe` disguised as `.pdf` rejected via magic-byte check; oversize file returns `413`; `../../etc/passwd` filename sanitized; stored outside web root |
| Injection | SQLi payloads treated as data; FTS5 special chars (`"OR NOT ( ) *`) never raise `500`; rich HTML strips `<script>`, `onerror=`, `javascript:` |
| Open Redirect | `/auth/login?next=https://evil.example` falls back to `/dashboard` |
| Health Privacy | `/free/health/*` does **not** persist rows when `save=false` or consent checkbox unchecked; educational disclaimer always present |
| External Links | Journal outbound anchors include `rel="noopener noreferrer"` and `target="_blank"`; ADM11 rejects non-`https://` URLs |

---

## 6. Running Tests

```bash
# Run default test suite (excludes live external network checks)
pytest -m "not external"

# With coverage report
pytest -m "not external" --cov=app --cov-report=term-missing tests/

# Run targeted layers
pytest tests/unit/
pytest tests/integration/
pytest tests/api/
pytest tests/security/

# Check live external links on curevitajournals.com
pytest -m external tests/integration/test_journal_links.py

# UI tests (after installing Playwright browsers)
pytest tests/ui/
```

**Coverage targets:**
- Core services, security helpers, health calculators & Application Framework: **≥ 85%**
- Overall `app/` codebase: **≥ 75%**

---

## 7. Accessibility, Browser & Responsive Checks

Before each release, manually verify key pages across:
- **Viewports:** `360×800` (mobile), `768×1024` (tablet), `1280×800` (laptop), `1920×1080` (desktop).
- **Browsers:** Latest Chrome, Firefox, Edge, and Safari (iOS/macOS if available).
- **Accessibility:** Keyboard-only navigation, visible focus states, form `<label>` links, image `alt` text, color contrast (WCAG 2.1 AA), Lighthouse accessibility check.

---

## 8. Pre-Release Gate Checklist (Phase 9)

- [ ] `pytest -m "not external"` passes with zero failures
- [ ] `alembic upgrade head` tested on a **copy** of the production SQLite backup
- [ ] `PRAGMA integrity_check;` returns `ok`
- [ ] All security tests and [../SECURITY.md](../SECURITY.md) pre-launch checklist pass
- [ ] Live external journal links verified (`pytest -m external`)
- [ ] SQLite WAL backup + restore drill completed successfully
- [ ] Responsive and cross-browser smoke tests passed on Home, Apply Now, Journals, User Dashboard, Admin Payment Records, and Certificate Verification
- [ ] Zero unexpected console errors, broken static assets, or `404` links
