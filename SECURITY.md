# Security Policy and Requirements – Curevita Research

**Project:** Curevita Research (https://curevita.org)
**Stack:** FastAPI · SQLAlchemy · Alembic · SQLite · Jinja2 · Bootstrap 5 · jQuery
**Deployment:** Linux, Gunicorn + Uvicorn workers under systemd, behind Nginx (no containers)
**Status:** Draft v1.0

This document has two parts: a **vulnerability reporting policy** (Part A) and the **security requirements** the project must meet (Part B).

> Context for this project: journals are hosted on a separate site (curevitajournals.com) and are linked only; there is no online payment gateway; SQLite is the database in local and production. Requirements below reflect these decisions.

---

# Part A – Reporting a Vulnerability

## Supported versions

| Version | Supported |
|---|---|
| Latest release on `main` | Yes |
| Older releases | Security fixes only if feasible |

## How to report

Please **do not** open a public issue for security problems.

- Email: `security@curevita.org` *(replace with the real address before publishing)*
- Include: description, affected URL or component, steps to reproduce, impact, and any proof of concept.
- Do not access, modify or delete data that is not yours, and do not run denial-of-service or social-engineering tests.

## Our commitments

| Stage | Target |
|---|---|
| Acknowledge report | within 3 business days |
| Initial assessment | within 7 days |
| Fix critical issues | as soon as possible, target 14 days |
| Fix other issues | target 30–90 days based on severity |
| Notify reporter when fixed | yes |

Good-faith research that follows these rules will not be pursued legally.

---

# Part B – Security Requirements

## 1. Security Principles

- **Secure by default:** deny access unless explicitly allowed.
- **Least privilege:** users, admins, services and file permissions get only what they need.
- **Defense in depth:** validation, authorization, logging and infrastructure controls work together.
- **Minimal data:** collect and keep only the personal data required.
- **Auditability:** sensitive and administrative actions are logged.

## 2. Assets and Data Classification

| Class | Examples | Handling |
|---|---|---|
| Critical | Password hashes, session/JWT secrets, `SECRET_KEY`, SMTP credentials, admin accounts | Never logged, never committed, restricted access |
| Sensitive personal | Names, emails, phones, academic and professional details, uploaded CVs and ID/supporting documents, health assessment data | Access-controlled, encrypted in transit, retention limited |
| Business | Applications, nominations, enquiries, quotations, payment status records | Role-restricted, audit-logged |
| Public | News, events, journal reference links, books, testimonials (approved) | Integrity protected |

## 3. Authentication

| Requirement | Detail |
|---|---|
| Password hashing | Argon2id or bcrypt with per-user salt; never store plaintext or reversible passwords |
| Password policy | Minimum 10 characters; block common/breached passwords; no composition rules that encourage weak patterns |
| Email verification | OTP, 6 digits, expires in 10 minutes, single use, max 5 attempts, resend throttled |
| Login protection | Rate limit per IP and per account; temporary lockout or backoff after repeated failures; generic error messages (no user enumeration) |
| Password reset | Random single-use token, 30-minute expiry, token stored hashed, invalidated after use or password change |
| Sessions | Secure, HttpOnly, SameSite=Lax (or Strict) cookies; rotate session ID on login; idle and absolute timeouts; logout invalidates server-side |
| Admin accounts | Separate admin login (ADM01); stricter rate limits; strong passwords required; 2FA (TOTP) recommended and planned |
| Token approach | Choose cookies-with-sessions or JWT project-wide. If JWT: short-lived access tokens, signed with a strong key, algorithm pinned, no sensitive data in payload |

## 4. Authorization and RBAC

| Role | Scope |
|---|---|
| `super_admin` | Full access, settings, audit logs, role management |
| `admin` | Platform management except super-admin functions |
| `editor` | CMS, news, events, publication content |
| `reviewer` | Nomination and application review |
| `user` | Own data only |

Requirements:

- Enforce authorization **on the server** in route dependencies (for example `require_role(...)`, `require_permission(...)`). Hiding buttons in the UI is not security.
- Check **object ownership** on every user-facing read/update/download to prevent IDOR (users must not access other users' applications, documents, certificates, payments or tickets by changing an ID).
- Admin routes live under `/admin/...` and are denied by default to non-admin roles.
- Role changes are restricted to `super_admin` and are audit-logged.
- Use unguessable identifiers (UUID or random tokens) for public-facing records such as certificates and downloads where practical.

## 5. Input Validation and Output Encoding

- Validate all input with **Pydantic** schemas (type, length, format, allowed values).
- Use SQLAlchemy ORM or parameterized queries only; **no string-built SQL**, including in SQLite FTS5 queries (sanitize or escape search terms).
- Jinja2 **autoescape must remain enabled**; avoid `|safe` except for admin-authored rich content that has been sanitized (for example with `bleach` or `nh3`).
- Rich text from CMS/news is sanitized on save and on render with an allow-list of tags and attributes.
- Validate and canonicalize redirect targets (`next` parameter) to prevent open redirects; allow only same-site relative paths.
- Reject unexpected fields and oversized request bodies.

## 6. CSRF, CORS and Browser Protections

| Control | Requirement |
|---|---|
| CSRF | Token required on all state-changing requests (forms and AJAX); validate on server; SameSite cookies as an extra layer |
| CORS | Disabled by default; if needed, allow only specific trusted origins; never `*` with credentials |
| Security headers | `Content-Security-Policy` (restrict scripts/styles to self and approved CDNs), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` (or CSP `frame-ancestors`), `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `Strict-Transport-Security` |
| Subresource Integrity | Use SRI hashes for any third-party CDN assets (Bootstrap, jQuery) or host them locally |
| Clickjacking | Prevented by frame-ancestors/X-Frame-Options |

## 7. File Upload Security

Uploads are used for enquiries, nominations, applications, CVs and supporting documents.

- Allow-list file types per form (for example PDF, DOCX, JPG, PNG); check **extension and MIME type and file signature** (magic bytes).
- Enforce size limits at Nginx (`client_max_body_size`) and in the application (for example 10–20 MB per file, limited count per request).
- Rename files to random names; never trust the client filename; strip path components.
- Store uploads **outside the web root** and outside the static directory; never serve them directly from a path that could execute content.
- Serve downloads only through a permission-checked route with `Content-Disposition: attachment` and correct `Content-Type`.
- Scan for malware (for example ClamAV) where feasible, especially for documents opened by staff.
- Do not process uploaded archives or office macros automatically.
- Restrict images used publicly (profile pictures, gallery) to re-encoded images to remove embedded payloads and metadata.
- Keep upload directory permissions minimal (no execute bit).

## 8. Data Protection and Privacy

| Topic | Requirement |
|---|---|
| Transport | HTTPS only; redirect HTTP to HTTPS; TLS 1.2+ ; HSTS enabled |
| Data at rest | SQLite database file and uploads stored outside the web root with permissions limited to the application user (for example `0600` for the database, `0700` for directories); use full-disk or volume encryption on the server where available |
| Secrets | Loaded from environment variables or a protected file; `.env` never committed; rotate on suspected exposure |
| Logging | Never log passwords, OTPs, tokens, full document contents or health data |
| Retention | Define and document retention periods for applications, documents, enquiries and logs; delete or anonymize on request where legally required |
| Data subject requests | Provide a process for access, correction and deletion of personal data |
| Cookies | Cookie notice and consent where required; essential cookies flagged Secure/HttpOnly |
| Legal pages | Privacy Policy, Terms and Conditions, Refund Policy and Cookie notice published |

### Health and wellbeing tools (Free Facilities)

- Calculators and assessments run **client-side or statelessly by default**; results are **not stored** unless the user gives explicit consent.
- If stored, treat as sensitive personal data: link only to the user's account, limit admin access, allow deletion.
- Always show the educational disclaimer; never present output as medical diagnosis.
- Do not send health data to third-party analytics.

## 9. Payments and Fees (No Online Gateway)

Because no payment gateway is integrated:

- The platform **never collects, processes or stores card, UPI-PIN or bank credentials**.
- Fees are displayed as information; payment status is recorded manually by authorized admins with a reference note.
- Only authorized roles may change a payment status; every change is audit-logged (who, when, old and new value).
- Payment-proof uploads (if used) follow the file upload rules above.
- If a gateway is added in future, add: server-side signature verification, idempotent webhook handling, and PCI-aligned practices (use hosted payment pages; do not store card data).
- Warn users about fraud: official payment instructions only appear on the website and official emails.

## 10. External Journal Site (curevitajournals.com)

- Manuscript submission, peer review, article hosting and editorial functions are on the separate journals site; their security is managed there.
- Links to the journals site are stored in settings and editable only by authorized admins.
- Open external links with `rel="noopener noreferrer"` and `target="_blank"`.
- Do not share user credentials between this site and the journals site. If single sign-on is ever introduced, use a standard protocol (OAuth2/OIDC) and a separate security review.
- Do not embed the journals site in iframes unless both sites configure frame policies intentionally.
- Periodically verify that stored external links are valid and point to the expected domain (guard against link hijacking).

## 11. SQLite-Specific Security

| Risk | Control |
|---|---|
| Database file exposure | Keep the `.db`, `-wal` and `-shm` files outside the web root; deny direct access in Nginx; add `*.db*` to `.gitignore` |
| Wrong permissions | Owned by the app user, mode `0600`; directory `0700` |
| Backup leakage | Backups encrypted or stored in access-restricted location; test restores |
| Write contention / availability | Enable WAL, set a busy timeout, limit worker count, keep transactions short |
| Data integrity | `PRAGMA foreign_keys=ON`; run `PRAGMA integrity_check` periodically |
| Migrations | Take a backup before every Alembic migration; test migrations on a copy first |
| SQL injection | ORM/parameterized queries only; sanitize FTS5 search syntax |
| Multi-instance | Do not run multiple servers against one SQLite file over network storage |

## 12. Rate Limiting and Abuse Prevention

| Endpoint group | Suggested limit |
|---|---|
| Login / admin login | 5 attempts per 15 minutes per IP + account |
| OTP request / verify | 3 requests per 10 minutes; 5 verify attempts per OTP |
| Registration / password reset | 5 per hour per IP |
| Contact, enquiry and application forms | 10 per hour per IP |
| File upload | 20 per hour per user |
| Global per-IP | Reasonable ceiling enforced at Nginx (`limit_req`) |

- Add CAPTCHA (privacy-respecting option) on public forms if spam occurs.
- In-memory rate limiting is per-process; with multiple Gunicorn workers use Nginx `limit_req` as the primary control, or a shared store later.
- Honeypot fields and server-side email validation on enquiry forms.

## 13. Email Security

- Use SPF, DKIM and DMARC on the sending domain.
- Email templates must not include secrets; links use single-use, expiring tokens.
- Escape user-provided content in emails; guard against header injection (strip newlines in subject/recipient fields).
- Throttle outgoing mail per user and per IP to prevent abuse of contact and OTP forms.
- Do not reveal whether an email is registered in reset or login responses.

## 14. Logging, Monitoring and Audit

**Audit log (ADM27)** records, at minimum: admin logins, failed logins, role/permission changes, user activation or deactivation, content publish/unpublish, application and nomination decisions, payment status changes, document downloads by staff, settings changes, data exports.

| Field | Content |
|---|---|
| Actor | User ID and role |
| Action | Event name |
| Target | Entity type and ID |
| Change | Before/after summary (no secrets) |
| Context | Timestamp, IP, user agent, request ID |

- Audit logs are append-only for application users; only `super_admin` can view them.
- Application logs use request IDs, rotate regularly and are protected by file permissions.
- Set up alerts for repeated failed logins, error spikes and unusual admin activity.

## 15. Infrastructure and Deployment Security

**Server (Linux)**

- Keep OS and packages patched; enable automatic security updates.
- Firewall: allow only 80/443 and restricted SSH; no public database ports (SQLite has none).
- SSH: key-based login only, disable root login and password login; use fail2ban or equivalent.
- Run the app as a **non-root dedicated user** via systemd with hardening options (for example `NoNewPrivileges=true`, `ProtectSystem=strict`, `PrivateTmp=true`, limited `ReadWritePaths` for the database and uploads).
- Separate permissions for code (read-only to the app user) and data (writable).

**Nginx**

- TLS with modern ciphers; auto-renewed certificates (for example Let's Encrypt).
- HSTS, security headers, `client_max_body_size`, request timeouts, `limit_req`.
- Block access to hidden files, `.env`, `.git`, `*.db`, backups and source files.
- Hide server version (`server_tokens off`).
- Serve uploads only through the application, not via an open `location`.

**Application configuration**

- `DEBUG=false` and docs exposure decided deliberately in production (restrict or disable `/docs` and `/redoc` for non-admins or on public hosts).
- Trusted hosts configured (`TrustedHostMiddleware`); correct proxy header handling.
- Custom error pages that do not leak stack traces.
- Unique, long, random `SECRET_KEY` per environment.

**Backups**

- Automated daily SQLite backups (`sqlite3 .backup` or `VACUUM INTO`) plus uploads backup.
- Keep copies off-server, encrypted, with defined retention and a **tested restore procedure**.

## 16. Dependency and Supply-Chain Security

- Pin dependency versions in `requirements.txt`; use a lock file or hashes where possible.
- Review dependency updates monthly; run `pip-audit` (or equivalent) manually before releases.
- Prefer well-maintained packages; avoid abandoned libraries.
- Host or SRI-pin front-end libraries (Bootstrap, jQuery); keep them updated.
- Review third-party scripts (analytics, social widgets) for privacy and security impact.
- Keep `.gitignore` covering `.env`, `*.db`, `uploads/`, backups and keys; scan history for leaked secrets before going public.

## 17. Secure Development Practices

- Code review required for all changes; security-sensitive areas (auth, uploads, RBAC, admin) need extra scrutiny.
- Follow OWASP ASVS and OWASP Top 10 as the review baseline.
- No secrets, personal data or production database copies in the repository or test fixtures.
- Use fake data in development; if production data is needed for debugging, anonymize it.
- Add tests for authentication, authorization (including IDOR cases), validation, upload restrictions and rate limits (see TESTING.md).

## 18. OWASP Top 10 Mapping

| Risk | Primary controls in this project |
|---|---|
| A01 Broken Access Control | RBAC dependencies, ownership checks, deny by default, audit logs |
| A02 Cryptographic Failures | HTTPS/HSTS, Argon2/bcrypt, hashed reset tokens, protected secrets and database file |
| A03 Injection | ORM only, Pydantic validation, FTS5 sanitization, Jinja2 autoescape, HTML sanitization |
| A04 Insecure Design | Threat review per module, shared secure services (files, notifications), minimal data |
| A05 Security Misconfiguration | Hardened Nginx/systemd, debug off, security headers, docs restricted |
| A06 Vulnerable Components | Pinned deps, `pip-audit`, SRI/local assets, monthly review |
| A07 Identification and Authentication Failures | OTP, rate limits, lockouts, session rules, optional admin 2FA |
| A08 Software and Data Integrity Failures | Reviewed code, pinned dependencies, SRI, safe deserialization (no `pickle` on untrusted data) |
| A09 Security Logging and Monitoring Failures | Audit logs, request IDs, alerts |
| A10 SSRF | No user-controlled server-side fetches; if URL fetching is added, allow-list hosts and block internal ranges |

## 19. Incident Response

| Step | Action |
|---|---|
| 1. Detect | Alerts, user report, or vulnerability report |
| 2. Contain | Disable affected feature or account, rotate secrets, block offending IPs, take the site offline if needed |
| 3. Assess | Determine scope using audit logs and server logs; identify affected data |
| 4. Eradicate | Fix the root cause, patch, remove malicious files or accounts |
| 5. Recover | Restore from verified backup if necessary; monitor closely |
| 6. Notify | Inform affected users and authorities as required by applicable law |
| 7. Review | Document lessons learned and update this policy and tests |

Maintain a contact list (technical owner, site owner, hosting provider) and keep it current.

## 20. Pre-Launch Security Checklist

**Application**
- [ ] `DEBUG=false`; unique `SECRET_KEY`; `.env` not in repository
- [ ] CSRF protection enabled on all state-changing routes
- [ ] RBAC and ownership checks tested (including IDOR attempts)
- [ ] Password hashing, OTP and reset flows tested
- [ ] Rate limits configured and tested
- [ ] Upload validation, size limits and permission-checked downloads tested
- [ ] Jinja2 autoescape on; rich content sanitized
- [ ] Error pages do not leak internals; `/docs` access decided
- [ ] External journal links verified and use `noopener noreferrer`
- [ ] Health tools do not store data without consent

**Data**
- [ ] SQLite file outside web root with `0600` permissions; WAL enabled
- [ ] Backups automated, encrypted, off-server, restore tested
- [ ] Retention policy documented; privacy policy and terms published

**Infrastructure**
- [ ] HTTPS with valid certificate; HSTS on
- [ ] Security headers verified (CSP, X-Frame-Options, etc.)
- [ ] Nginx blocks `.env`, `.git`, `*.db`, backups; `server_tokens off`
- [ ] App runs as non-root with systemd hardening
- [ ] Firewall configured; SSH hardened; fail2ban active
- [ ] OS and dependencies updated; `pip-audit` clean or risks accepted

**Operations**
- [ ] Audit logging enabled and reviewed
- [ ] Monitoring and alerts active
- [ ] Incident response contacts documented
- [ ] Vulnerability reporting address (`security@curevita.org`) live

## 21. Related Documents

| Document | Purpose |
|---|---|
| `ARCHITECTURE.md` | System design and security architecture |
| `DATABASE.md` | Schema and data retention details |
| `TESTING.md` | Security test plan |
| `TODO.md` | Security-related implementation tasks |
| `CONTRIBUTING.md` | Review and development rules |

---

*Review this document at least every six months and after any major architectural change or security incident.*