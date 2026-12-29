# Curevita Research – Project Scope (v2)

**Project:** Curevita Research (https://curevita.org)
**Organization:** Curevita Research Innovative Autonomous Organization (CRIAO) / Curevita Research Pvt. Ltd.
**Document Version:** v2.0 (Phase 0 Final Baseline)
**Last Updated:** 2026-12-23
**Status:** Ready for stakeholder sign-off

> This document supersedes the v1 draft scope embedded in `docs/project_details.md` by incorporating all **v2 Scope Decisions** (SQLite, external journals, no payment gateway, no Docker/CI/Redis), verified live journal URLs, and resolved Phase 0 architectural/policy decisions.

---

## 1. Executive Summary

Curevita Research is a unified digital platform serving researchers, students, academicians, institutions, authors, startups, and partners across three interfaces:

1. **Public Website** (`/`): Informational pages, service catalogs, directories, enquiries, Apply Now hub, and free educational tools.
2. **User Dashboard** (`/dashboard/...`): Registered user workspace for profile, applications, event/publishing submissions, manual payment status, certificates, documents, notifications, and support tickets.
3. **Admin Dashboard** (`/admin/...`): Role-gated operations console for CMS, users, applications, enquiries, events, awards, manual payment verification, journal reference links, reports, settings, and audit logs.

---

## 2. Core v2 Scope Decisions

| Area | Decision | Impact |
|---|---|---|
| **Database** | **SQLite 3** for both local development and production | No PostgreSQL setup. SQLAlchemy 2.x + Alembic (`render_as_batch=True`), `WAL` mode, `PRAGMA foreign_keys=ON`, `busy_timeout=5000`, and **FTS5** for global search. |
| **Journals** | Hosted externally at **https://curevitajournals.com** | Curevita keeps only lightweight reference pages and verified direct links (`target="_blank" rel="noopener noreferrer"`). **Removed:** manuscript submission/review workflow, reviewer assignment, article storage/search, article PDF/DOI pages, editorial board profiles, and **ADM12**. |
| **Payments** | **No payment gateway / Payment Service** | Fees are displayed as informational values. Payment is collected offline/externally (bank transfer, UPI, or institutional PO). Admins manually record `pending` / `paid` / `waived` with a reference note (audit-logged). |
| **Infrastructure** | **No Docker, no CI pipeline, no Redis/worker queue** | Run directly on Linux with Gunicorn + Uvicorn workers under `systemd` behind Nginx. Lightweight async work uses FastAPI `BackgroundTasks`; periodic tasks use OS `cron`. |

---

## 3. Resolved Phase 0 Decisions

| # | Decision Topic | Resolution | Details / Owner Action |
|---|---|---|---|
| D-01 | **Authentication mechanism** | **Server-side session cookie** | Cookie name `curevita_session`; opaque random token stored hashed in SQLite `sessions` table; `HttpOnly`, `SameSite=Lax`, `Secure=True` in production; idle timeout **60 min**, absolute timeout **24 h**; rotated on login; deleted server-side on logout. |
| D-02 | **File storage location** | **Local disk outside web root** | Dev: `./uploads/` (gitignored). Prod: `/var/lib/curevita/uploads/` (mode `0700`, non-root owner). Random UUID filenames partitioned by `YYYY/MM/`. Served only via permission-checked routes (`GET /api/v1/files/{id}`) with `Content-Disposition: attachment`. Max 20 MB per file (configurable). |
| D-03 | **Journal direct URLs (`curevitajournals.com`)** | **Verified live (HTTP 200)** | All 5 journals and subpage routes verified on 2026-12-23 (see Section 5). Stored in SQLite `journal_references` table and editable by admins in ADM11. **Important catch:** FHIMA uses slug `fhim` (not `fhima`). |
| D-04 | **DOI / ISBN handling** | **Manual entry for books** | Editors manually enter assigned ISBN/DOI strings on `books` records in ADM13. No automated agency API integration (Crossref/ISBN portal) in scope. |
| D-05 | **Data retention policy** | **Tiered retention by data class** | Defined in Section 6 below and `docs/DATABASE.md`. Supports user access, correction, and deletion/anonymization requests (GDPR/DPDP-aligned). *Pending final legal review prior to public launch.* |
| D-06 | **Fee collection & admin recording** | **Offline/external + manual verification** | Platform displays fee amount, currency (`INR` / optional `USD`), and official payment instructions (bank transfer / UPI / institutional PO). Application creates a `payment_records` row (`status=pending`). User submits external payment reference or sends proof. Authorized admin (`admin`/`super_admin`) verifies receipt externally and updates status to `paid` or `waived` with `reference_note` (mandatory when `paid`/`waived`). Every change is audit-logged and notifies the user by email. *Stakeholder to supply official bank/UPI details and refund policy text before launch.* |

---

## 4. Delivery Levels & Priority Confirmation

Work is divided into three delivery levels so the core platform can launch cleanly without waiting for secondary or advanced modules.

| Level | Priority | Phases | Modules Included |
|---|---|---|---|
| **Level 1** | 🔴 Essential | Phase 0, 1, 2, 3, 4, 9 | Planning & docs; Foundation (FastAPI, SQLite, auth, RBAC, base UI); Core website & CMS (Home, About, News, Testimonials, Contact, R&D/Lab, Internships, Collaboration, FTS5 Search); Writing & Publishing + Book catalog + External Journal reference links; Events & Awards + Application Framework + Apply Now; Testing & Production deployment (no Docker). |
| **Level 2** | 🟠 High | Phase 5, 6, 7 *(core)* | User Dashboard (A06–A15); Admin Dashboard (ADM02–ADM27 excl. ADM12); Manual Payment Records (ADM22); CurevitaHelp (P11, P77–P83); Curevita Shop (P15, ADM19); Technology Business Incubator (P16, P98–P106, ADM20). |
| **Level 3** | 🟢 Advanced | Phase 7 *(Earn)*, Phase 8 | Earn with Curevita affiliate/referral program (P13, P91–P97, ADM17); Free Facilities & Health/Wellbeing Tools (P17, P107–P117, ADM21); Visitor analytics integration; Advanced reports; Scheduled `cron` automation (reminders, cleanup, backups). |

### Stakeholder Confirmation Checklist

| Role | Scope / Decision Confirmed | Status | Date |
|---|---|---|---|
| Project Owner / Sponsor | Level 1 / 2 / 3 priority order & v2 removals | Pending formal sign-off | — |
| Operations / Finance | Offline payment instructions (bank/UPI/PO) & fee schedule | Pending details | — |
| Legal / Compliance | Privacy Policy, Terms, Refund Policy & data retention schedule | Pending review | — |
| Publishing Lead | Verified `curevitajournals.com` URLs & book ISBN/DOI workflow | URLs verified; sign-off pending | 2026-12-23 |
| Technical Lead | SQLite, session cookies, local storage, non-Docker deployment | Baseline finalized | 2026-12-23 |

---

## 5. Verified External Journal URLs (`curevitajournals.com`)

Verified live via HTTP `200 OK` on **2026-12-23**.

| Code | Journal Name | Slug | Home | About | Current Issue | Archive | Peer Review |
|---|---|---|---|---|---|---|---|
| **FHIMA** | Frontiers of Health Innovations and Medical Advances | `fhim` *(not `fhima`)* | `https://curevitajournals.com/fhim/home` | `/fhim/about` | `/fhim/current_issue` | `/fhim/archive` | `/fhim/peer_reviewed` |
| **FERI** | Frontiers in Environmental Revolutionary Innovation | `feri` | `https://curevitajournals.com/feri/home` | `/feri/about` | `/feri/current_issue` | `/feri/archive` | `/feri/peer_reviewed` |
| **CRIN** | Curevita Research International Nexus | `crin` | `https://curevitajournals.com/crin/home` | `/crin/about` | `/crin/current_issue` | `/crin/archive` | `/crin/peer_reviewed` |
| **CIBDI** | Curevita Innovation of BioData Intelligence | `cibdi` | `https://curevitajournals.com/cibdi/home` | `/cibdi/about` | `/cibdi/current_issue` | `/cibdi/archive` | `/cibdi/peer_reviewed` |
| **FAAI** | Frontiers of Agri & Animal Innovation | `faai` | `https://curevitajournals.com/faai/home` | `/faai/about` | `/faai/current_issue` | `/faai/archive` | `/faai/peer_reviewed` |

**Common journal subpage links (all return HTTP 200 / anchor targets):**
- **Author / Submission Guidelines:** `https://curevitajournals.com/{slug}/home#submission-guidelines` & `#publication-guidelines`
- **Editorial Board:** `https://curevitajournals.com/{slug}/home#team`
- **Manuscript Submission / Author Portal:** `https://curevitajournals.com/login`
- **External Journal Fee Page:** `https://curevitajournals.com/{slug}/payment`

> All links are stored in SQLite (`journal_references`), editable in ADM11, rendered with `target="_blank" rel="noopener noreferrer"`, and checked during Phase 9 testing.

---

## 6. Data Retention Policy

| Data Class | Retention Period | Post-Retention Action |
|---|---|---|
| User accounts (active) | While account remains active | Anonymize/delete within 30 days of verified deletion request (retaining legally required financial/audit references) |
| Inactive unverified accounts | **30 days** | Hard delete via scheduled cleanup job |
| Sessions, OTP tokens, password reset tokens | **Expired + 7 days** | Hard delete via scheduled cleanup job |
| Applications, nominations, enrollments & supporting docs | **5 years** after completion/decision *(or longer if required by accreditation)* | Archive/purge personal documents; retain anonymized summary counts |
| Lab, publishing, collaboration & contact enquiries | **3 years** after closure | Purge personal contact fields & uploaded attachments |
| Payment records & receipts (manual offline records) | **7 years** (financial/tax audit compliance) | Retain immutable ledger; no hard delete |
| Issued certificates & verification records | **Indefinite** (academic verification integrity) | Revocation marks status `revoked` without deleting certificate ID |
| Health & wellbeing results *(opt-in only)* | Until user deletes or **1 year** from last save | Hard delete immediately upon user request |
| Newsletter subscriptions | Until user unsubscribes | Remove email or mark suppressed |
| Audit logs (ADM27) | **3 years** online (archived off-server up to 7 years) | Append-only; never edited or deleted by app users |
| Application / server logs | **90 days** rotated | Auto-delete via `logrotate` |
| SQLite & uploads backups | **30 daily + 12 monthly** encrypted off-server snapshots | Overwrite on rotation |

---

## 7. Complete In-Scope Inventory (Page IDs)

### 7.1 Public Website (`P01–P117`)

| Module | Page IDs | Level | v2 Notes |
|---|---|---|---|
| Main Website & Info | P01 Home, P02 About Us, P10 News & Notifications, P14 Testimonials, Contact Us | L1 | CMS-driven; Contact Us included |
| R&D & Laboratory | P03, P18–P24 | L1 | Service catalog, enquiries, quotation requests, uploads, tracking |
| Internships & Certifications | P04, P25–P31 | L1 | Programs, application, eligibility check, batches, certificates & public verification (P31) |
| Writing, Publishing & Books | P05, P32–P44, P53 | L1 | Info pricing, 6-section enquiry, book registration, manual ISBN/DOI, purchase links |
| Books & Journals (Ref Only) | P06, P45–P46 *(ref pages)*; P47–P52 *(direct external links)* | L1 | Redirects/links to `curevitajournals.com`; **no internal manuscript/review/article system** |
| Conferences & Events | P07, P54–P61, P63–P64; P62 *(fee info only)* | L1 | Shared event model; registrations, abstracts/papers, speakers, certificates, gallery |
| Awards & Nominations | P08, P65–P71, P73–P74; P72 *(fee info only)* | L1 | Individual/institutional & honorary doctorate nominations, tracking, winners |
| Apply Now Hub | P09 | L1 | Dynamic Application Framework; research paper entry links to `curevitajournals.com` |
| News & Notifications | P75–P76 | L1 | Listing, filters, FTS5 search, details, attachments, social sharing |
| Collaboration & MoUs | P12, P84–P90 | L1/L2 | Academic, hospital, lab, industry, MoU tiers & enquiries |
| CurevitaHelp | P11, P77–P83 | L2 | Opportunities, institutional directory, membership/promotional enquiries |
| Curevita Shop | P15 | L2 | Catalog, categories, recommendations, external marketplace links |
| Technology Business Incubator | P16, P98–P106 | L2 | 6 verticals, pre/core/scale-up stages, mentors, startups, projects, milestones |
| Earn with Curevita | P13, P91–P97 | L3 | Affiliate onboarding, referral codes, tracking, commissions, manual payout requests |
| Free Facilities & Health Tools | P17, P107–P117 | L3 | Free events, open-access links, BMI/BMR/TDEE/WHR/body-fat, wellbeing, lifestyle audit, unified PDF report (educational disclaimer, consent-only saving) |

### 7.2 Auth & User Account (`A01–A15`)

| IDs | Pages | Level |
|---|---|---|
| A01–A05 | Login, Register, Email OTP Verification, Forgot Password, Reset Password | L1 |
| A06–A15 | Dashboard Overview, My Profile (ORCID), My Applications, Application Details, My Submissions (events/publishing only), My Payments (manual records), My Certificates, My Documents, Notifications, Support Tickets | L2 |

### 7.3 Admin Dashboard (`ADM01–ADM27`)

| IDs | Pages | Level | v2 Notes |
|---|---|---|---|
| ADM01 | Admin Login | L1 | Separate route, stricter rate limits |
| ADM02–ADM06 | Dashboard, Users, Content/Menus, Banners, News | L2 | Basic CMS starts in Phase 2 |
| ADM07–ADM11 | Events, Internships, Laboratory, Publications, **Journals (links only)** | L2 | ADM11 manages name, summary & external URLs only |
| ~~ADM12~~ | ~~Manuscript Management~~ | **Removed** | Handled on `curevitajournals.com` |
| ADM13–ADM16 | Books (manual ISBN/DOI), Awards, Nomination Review, Collaboration | L2 | |
| ADM17 | Earn with Curevita (Affiliates/Commissions/Manual Payouts) | L3 | |
| ADM18–ADM20 | Testimonials, Shop, Incubator | L2 | |
| ADM21 | Free Facilities Management | L3 | |
| ADM22 | **Payment Records** (manual verification & notes) | L2 | No gateway, no automated refunds engine |
| ADM23–ADM27 | Email Templates, Contact Enquiries, Reports & Exports, Website Settings (incl. journal URLs), Audit Logs | L2 | Audit logs read-only, `super_admin` only |

---

## 8. Explicitly Out of Scope (v2)

The following items are **excluded** from the current project build:

1. Online payment gateway integration (Razorpay/Stripe/PayU), card/UPI-PIN handling, payment webhooks, automated refund engine.
2. Journal manuscript submission workflow, peer-review assignments, reviewer dashboards, article storage/search/PDF/DOI pages, editorial board profiles (`curevitajournals.com` owns these).
3. Automated DOI/ISBN registration agency APIs.
4. Dockerfiles, `docker-compose.yml`, container registries, Kubernetes, CI/CD pipelines.
5. Redis, Celery/Arq, or external message brokers.
6. PostgreSQL server administration and multi-host horizontal scaling.
7. Medical diagnosis, clinical advice, or treatment recommendations (health tools are educational only).
8. ERP internal operations beyond the documented dashboard/link (external ERP login link only if URL confirmed).
9. Multi-language localization, PWA/mobile app, live chat/chatbot, and admin 2FA (recorded in Backlog).

---

## 9. Assumptions, Dependencies & Risks

| Type | Item | Mitigation |
|---|---|---|
| Dependency | Official Curevita branding, copy, fee schedule, bank/UPI instructions, legal texts | Use clearly marked placeholders until provided by stakeholders |
| Dependency | SMTP credentials for OTP and notifications | Console/log email backend in development |
| Dependency | Linux VPS/host with Python 3.11+, Nginx, TLS domain access | Document exact server setup in Phase 9 |
| Risk | SQLite write contention under heavy bursts | WAL mode, `busy_timeout=5000`, short transactions, 2–4 Gunicorn workers, load test in Phase 9 |
| Risk | External `curevitajournals.com` link drift/breakage | Links stored in DB (ADM11) + automated link-check test in Phase 9 |
| Risk | Health tool privacy/liability | Stateless by default, explicit consent for saving, prominent educational disclaimer |
| Risk | Manual payment fraud/disputes | Fraud warning notice on payment instructions; only authorized admins mark `paid`; full audit trail |

---

## 10. Related Documents

- [SRS.md](SRS.md) — Detailed functional & non-functional requirements
- [ARCHITECTURE.md](ARCHITECTURE.md) — System design, layering, ADRs
- [DATABASE.md](DATABASE.md) — SQLite schema, ERD, FTS5, retention
- [ROUTES.md](ROUTES.md) — Complete page and API route mapping
- [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | [WIREFRAMES.md](WIREFRAMES.md) | [TESTING.md](TESTING.md) | [TODO.md](TODO.md) | [../SECURITY.md](../SECURITY.md)
