# Route Specification – Curevita Research

**Project:** Curevita Research (<https://curevita.org>)
**Document Version:** v2.0 (Phase 0 Baseline)
**Last Updated:** 2026-12-23

> This document maps **server-rendered HTML page routes** (`P01–P117`, `A01–A15`, `ADM01–ADM27` excluding removed `ADM12`), system endpoints, and outbound journal links. JSON API endpoints under `/api/v1` are documented in [API_DOCUMENTATION.md](API_DOCUMENTATION.md).

---

## 1. Conventions & Route Zones

| Zone | Prefix | Auth | Template Folder |
|---|---|---|---|
| System | `/health`, `/sitemap.xml`, `/robots.txt` | Public | N/A |
| Public HTML | `/` | Public *(some forms require `user`)* | `app/templates/public/` |
| Auth HTML | `/auth/...` | Anonymous / Authenticated | `app/templates/auth/` |
| User Dashboard HTML | `/dashboard/...` | `user` (verified session) | `app/templates/user/` |
| Admin Dashboard HTML | `/admin/...` | `reviewer` / `editor` / `admin` / `super_admin` | `app/templates/admin/` |
| JSON API | `/api/v1/...` | Per-endpoint | JSON (see [API_DOCUMENTATION.md](API_DOCUMENTATION.md)) |

**Redirect & external link rules:**
- Unauthenticated access to protected HTML routes redirects to `/auth/login?next=<relative_path>` (validated same-site relative path only).
- All links to `https://curevitajournals.com` open in a new tab with `target="_blank" rel="noopener noreferrer"`.

---

## 2. System Routes

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | Public | App + SQLite `SELECT 1` health check (returns JSON `200`/`503`) |
| GET | `/sitemap.xml` | Public | Dynamic XML sitemap |
| GET | `/robots.txt` | Public | Crawler directives (disallows `/admin/`, `/dashboard/`, `/auth/`, `/api/`) |

---

## 3. Public Website Routes (`P01–P117`)

### 3.1 Main Website, News, Testimonials & Legal (Phase 2 — L1)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P01 | GET | `/` | `public/home.html` | Hero banners, services, featured journal links, books, events, news, newsletter |
| P02 | GET | `/about` | `public/about.html` | History, vision, mission, leadership, advisory councils, achievements |
| — | GET/POST | `/contact` | `public/contact.html` | Contact Us form + office details |
| — | GET | `/search` | `public/search.html` | Global SQLite FTS5 search (`?q=&type=`) |
| P10, P75 | GET | `/news` | `public/news/list.html` | Filter by category, search, date, pagination |
| P76 | GET | `/news/{slug}` | `public/news/detail.html` | News detail, attachments, share links |
| P14 | GET | `/testimonials` | `public/testimonials.html` | Approved testimonials with category filter |
| — | GET | `/privacy-policy` | `public/legal/privacy.html` | Legal page |
| — | GET | `/terms` | `public/legal/terms.html` | Legal page |
| — | GET | `/refund-policy` | `public/legal/refund.html` | Clarifies offline/external fee & refund policy |
| — | GET | `/cookie-policy` | `public/legal/cookies.html` | Essential cookie notice |

### 3.2 R&D and Laboratory Solutions (`P03`, `P18–P24`) (Phase 2 — L1)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P03 | GET | `/laboratory` | `public/laboratory/index.html` | Overview & service catalog |
| P18 | GET | `/laboratory/research-and-development` | `public/laboratory/detail.html` | R&D capabilities |
| P19 | GET | `/laboratory/biologics` | `public/laboratory/detail.html` | Biologics bioanalytical lab |
| P20 | GET | `/laboratory/small-molecule` | `public/laboratory/detail.html` | Small molecule lab |
| P21 | GET | `/laboratory/drug-discovery` | `public/laboratory/detail.html` | Drug discovery & cheminformatics |
| P22 | GET | `/laboratory/advanced-analysis` | `public/laboratory/detail.html` | Microscopy, spectroscopy, NMR |
| P23 | GET | `/laboratory/equipment-reagents` | `public/laboratory/detail.html` | Equipment, chemicals & reagents |
| P24 | GET/POST | `/laboratory/enquiry` | `public/laboratory/enquiry.html` | Enquiry & quotation form with uploads |
| — | GET | `/laboratory/track` | `public/laboratory/track.html` | Track by `reference_no` + `email` |

### 3.3 Internships & Certifications (`P04`, `P25–P31`) (Phase 2 — L1)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P04 | GET | `/programs` | `public/programs/index.html` | Overview & all program types |
| P25 | GET | `/programs/internships` | `public/programs/list.html` | Filtered `type=internship` |
| P26 | GET | `/programs/training` | `public/programs/list.html` | Filtered `type=training` |
| P27 | GET | `/programs/certifications` | `public/programs/list.html` | Filtered `type=certification` |
| P28 | GET | `/programs/fdp` | `public/programs/list.html` | Filtered `type=fdp` |
| P29 | GET | `/programs/assessments` | `public/programs/list.html` | Filtered `type=assessment` |
| — | GET | `/programs/{slug}` | `public/programs/detail.html` | Eligibility, duration, batches, fee info |
| P30 | GET/POST | `/programs/{slug}/apply` | `public/apply/form.html` | Auth `user` (uses Application Framework) |
| P31 | GET | `/certificates/verify` | `public/certificates/verify.html` | Public verification form |
| P31 | GET | `/certificates/verify/{certificate_no}` | `public/certificates/verify.html` | Direct QR verification result |

### 3.4 Writing, Publishing & Books (`P05`, `P32–P44`, `P53`) (Phase 3 — L1)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P05 | GET | `/publishing` | `public/publishing/index.html` | Overview & catalog |
| P32 | GET | `/publishing/writing-services` | `public/publishing/service.html` | Writing services |
| P33 | GET | `/publishing/manuscript-writing` | `public/publishing/service.html` | Research manuscript preparation |
| P34 | GET | `/publishing/literature-review` | `public/publishing/service.html` | Literature review support |
| P35 | GET | `/publishing/thesis-support` | `public/publishing/service.html` | Thesis & dissertation support |
| P36 | GET | `/publishing/editing-proofreading` | `public/publishing/service.html` | Editing & proofreading |
| P37 | GET | `/publishing/book-publishing` | `public/publishing/service.html` | ISBN/DOI book publishing |
| P38 | GET | `/publishing/audio-books` | `public/publishing/service.html` | Audio book publishing |
| P39 | GET | `/publishing/multiformat` | `public/publishing/service.html` | Print, audio, video & eBooks |
| P40 | GET | `/publishing/packages` | `public/publishing/packages.html` | Informational pricing & packages |
| P41 | GET | `/publishing/authors` | `public/publishing/authors.html` | Author spotlight |
| P42 | GET/POST | `/publishing/enquiry` | `public/publishing/enquiry.html` | 6-section enquiry form with uploads |
| — | GET | `/publishing/track` | `public/publishing/track.html` | Track enquiry by `ref` + `email` |
| P43 | GET/POST | `/publishing/book-registration` | `public/apply/form.html` | Auth `user` (Application Framework) |
| P44 | GET | `/publishing/guidelines` | `public/publishing/guidelines.html` | Publication guidelines & policies |
| P53 | GET | `/books` | `public/books/list.html` | Published books catalog (search/filter) |
| P53 | GET | `/books/{slug}` | `public/books/detail.html` | Manual ISBN/DOI & purchase links |

### 3.5 Journals – Reference & External Links (`P06`, `P45–P52`) (Phase 3 — L1)

| Page ID | Method | Path | Target / Template | Notes |
|---|---|---|---|---|
| P06, P45 | GET | `/journals` | `public/journals/index.html` | Directory of FHIMA, FERI, CRIN, CIBDI, FAAI linking out |
| P46 | GET | `/journals/{code}` | `public/journals/detail.html` | Lightweight scope summary + direct action links (`fhim` for FHIMA) |
| P47 | External | `https://curevitajournals.com/login` | External (`_blank`) | Journal manuscript submission portal |
| P48 | External | `https://curevitajournals.com/{slug}/home#submission-guidelines` | External (`_blank`) | Author/submission guidelines |
| P49 | External | `https://curevitajournals.com/{slug}/peer_reviewed` | External (`_blank`) | Peer review information |
| P50, P51 | External | `https://curevitajournals.com/{slug}/current_issue` & `/archive` | External (`_blank`) | Published articles |
| P52 | External | `https://curevitajournals.com/{slug}/home#team` | External (`_blank`) | Editorial board |

> Slugs: `fhim` (FHIMA), `feri` (FERI), `crin` (CRIN), `cibdi` (CIBDI), `faai` (FAAI). Stored in SQLite `journal_references` (editable via ADM11).

### 3.6 Conferences & Events (`P07`, `P54–P64`) (Phase 4 — L1)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P07, P54 | GET | `/events` | `public/events/list.html` | Conferences & all events directory |
| P56 | GET | `/events/workshops` | `public/events/list.html` | Filtered `type=workshop` |
| P57 | GET | `/events/webinars` | `public/events/list.html` | Filtered `type=webinar,seminar` |
| P64 | GET | `/events/gallery` | `public/events/gallery.html` | Past event photos/videos |
| P55 | GET | `/events/{slug}` | `public/events/detail.html` | Schedule, speakers, venue/mode, deadlines, fee info (P62) |
| P58 | GET/POST | `/events/{slug}/register` | `public/apply/form.html` | Auth `user` (Application Framework) |
| P59 | GET/POST | `/events/{slug}/abstract` | `public/events/submit.html` | Auth `user` abstract submission |
| P60 | GET/POST | `/events/{slug}/paper` | `public/events/submit.html` | Auth `user` event paper submission |
| P61 | GET/POST | `/events/{slug}/speaker` | `public/events/submit.html` | Auth `user` speaker application |
| P62 | Info block | `/events/{slug}#fees` | Section inside detail | Informational fee & offline payment note |
| P63 | Info / Link | `/dashboard/certificates` | See A12 | Issued event certificates |

### 3.7 Awards & Nominations (`P08`, `P65–P74`) (Phase 4 — L1)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P08, P65 | GET | `/awards` | `public/awards/index.html` | Award directory |
| P67, P68 | GET | `/awards/categories` | `public/awards/categories.html` | Categories & subject tracks |
| P69 | GET | `/awards/honorary-doctorate` | `public/awards/honorary.html` | Honorary doctorate details & nominate CTA |
| P73 | GET | `/awards/track` | `public/awards/track.html` | Track nomination by `ref` + `email` |
| P74 | GET | `/awards/winners` | `public/awards/winners.html` | Published winners (year/category filter) |
| P66 | GET | `/awards/{slug}` | `public/awards/detail.html` | Eligibility, guidelines, fee info (P72) |
| P70, P71 | GET/POST | `/awards/{slug}/nominate` | `public/apply/form.html` | Auth `user`, individual/institutional nomination + uploads |

### 3.8 Apply Now Hub (`P09`) (Phase 4 — L1)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P09 | GET | `/apply` | `public/apply/index.html` | Centralized directory; research paper card links externally to `curevitajournals.com` |
| P09 | GET/POST | `/apply/{form_key}` | `public/apply/form.html` | Dynamic Application Framework form (`user` auth if required) |

### 3.9 Collaboration & Partnerships (`P12`, `P84–P90`) (Phase 2 — L1/L2)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P12, P84 | GET | `/collaboration` | `public/collaboration/index.html` | Overview & benefits |
| P85 | GET | `/collaboration/academic` | `public/collaboration/detail.html` | College & university partnerships |
| P86 | GET | `/collaboration/hospital` | `public/collaboration/detail.html` | Hospital & clinical partnerships |
| P87 | GET | `/collaboration/laboratory` | `public/collaboration/detail.html` | Laboratory partnerships |
| P88 | GET | `/collaboration/industry` | `public/collaboration/detail.html` | Industry partnerships |
| P89 | GET | `/collaboration/mou` | `public/collaboration/mou.html` | Institutional MoU tiers & request |
| P90 | GET/POST | `/collaboration/enquiry` | `public/collaboration/enquiry.html` | Partnership enquiry + uploads |
| — | GET | `/collaboration/track` | `public/collaboration/track.html` | Track enquiry by `ref` + `email` |

### 3.10 CurevitaHelp (`P11`, `P77–P83`) (Phase 7 — L2)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P11 | GET | `/curevitahelp` | `public/help/index.html` | Overview & featured updates |
| P77 | GET | `/curevitahelp/careers` | `public/help/opportunities.html` | Jobs & walk-ins |
| P78 | GET | `/curevitahelp/research` | `public/help/opportunities.html` | Fellowships, JRF/SRF, PhD |
| P79 | GET | `/curevitahelp/internships` | `public/help/opportunities.html` | Internship openings |
| — | GET | `/curevitahelp/opportunities/{slug}` | `public/help/opportunity_detail.html` | Details |
| P80 | GET | `/curevitahelp/institutions` | `public/help/institutions.html` | Institutional directory |
| P81 | GET | `/curevitahelp/institutions/{slug}` | `public/help/institution_detail.html` | Institution profile |
| P82 | GET/POST | `/curevitahelp/institutions/submit` | `public/help/institution_submit.html` | Auth `user` |
| P83 | GET | `/curevitahelp/plans` | `public/help/plans.html` | Informational promotional plans & ad enquiry |

### 3.11 Curevita Shop (`P15`) (Phase 7 — L2)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P15 | GET | `/shop` | `public/shop/list.html` | Categories, search, featured products |
| P15 | GET | `/shop/{slug}` | `public/shop/detail.html` | Details, recommendations & external marketplace links |

### 3.12 Technology Business Incubator (`P16`, `P98–P106`) (Phase 7 — L2)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P16, P98 | GET | `/incubator` | `public/incubator/index.html` | CBAT-TBI overview, model, portfolio |
| P99 | GET | `/incubator/verticals` | `public/incubator/verticals.html` | Six specialized verticals |
| P100 | GET | `/incubator/pre-incubation` | `public/incubator/stage.html` | Ignite Track |
| P101 | GET | `/incubator/core-incubation` | `public/incubator/stage.html` | Build & Validate Track |
| P102 | GET | `/incubator/scale-up` | `public/incubator/stage.html` | Commercialization Track |
| P103 | GET | `/incubator/mentorship` | `public/incubator/mentors.html` | Mentors & advisory |
| P104 | GET/POST | `/incubator/apply` | `public/apply/form.html` | Auth `user` startup application |
| P105 | GET/POST | `/incubator/projects/new` | `public/incubator/project_form.html` | Auth `user` innovation project submission |
| P106 | GET | `/dashboard/incubator` | `user/incubator.html` | Auth `user` milestones, funding, IP tracking |

### 3.13 Earn with Curevita (`P13`, `P91–P97`) (Phase 7 — L3)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P13, P91 | GET | `/earn` | `public/earn/index.html` | Program overview |
| P92 | GET | `/earn/faculty` | `public/earn/detail.html` | Faculty & guest editor opportunities |
| P93 | GET | `/earn/research-scholars` | `public/earn/detail.html` | Research scholars & scientific editing |
| P94 | GET | `/earn/student-ambassador` | `public/earn/detail.html` | Student ambassador program |
| P95 | GET | `/earn/campus-mobilizer` | `public/earn/detail.html` | Conference campus mobilizer |
| P96 | GET | `/earn/content-creator` | `public/earn/detail.html` | Research content creator |
| P97 | GET/POST | `/earn/register` | `public/apply/form.html` | Auth `user` onboarding (Application Framework) |

### 3.14 Free Facilities & Health Tools (`P17`, `P107–P117`) (Phase 8 — L3)

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| P17, P107 | GET | `/free` | `public/free/index.html` | Overview of free facilities |
| P108 | GET | `/free/events` | `public/free/events.html` | Free workshops & webinars |
| P109 | GET | `/free/resources` | `public/free/resources.html` | Open-access reading (links out to `curevitajournals.com`) |
| P110 | GET | `/free/mentorship` | `public/free/mentorship.html` | Free research mentorship info |
| P111 | GET | `/free/health/bmi` | `public/free/health/bmi.html` | BMI calculator |
| P112 | GET | `/free/health/bmr-tdee` | `public/free/health/bmr_tdee.html` | BMR & TDEE calculator |
| P113 | GET | `/free/health/whr` | `public/free/health/whr.html` | Waist-to-hip ratio calculator |
| P114 | GET | `/free/health/body-fat` | `public/free/health/body_fat.html` | Body fat estimator |
| P115 | GET | `/free/health/wellbeing` | `public/free/health/wellbeing.html` | Mental wellbeing self-assessment |
| P116 | GET | `/free/health/lifestyle` | `public/free/health/lifestyle.html` | Holistic lifestyle audit |
| P117 | GET | `/free/health/report` | `public/free/health/report.html` | Unified report + copy + PDF print + disclaimer |

---

## 4. Authentication Routes (`A01–A05`, `ADM01`) (Phase 1 — L1)

| Page ID | Method | Path | Template | Auth |
|---|---|---|---|---|
| A01 | GET/POST | `/auth/login` | `auth/login.html` | Anonymous |
| A02 | GET/POST | `/auth/register` | `auth/register.html` | Anonymous |
| A03 | GET/POST | `/auth/verify-email` | `auth/verify_email.html` | Anonymous / Pending |
| A04 | GET/POST | `/auth/forgot-password` | `auth/forgot_password.html` | Anonymous |
| A05 | GET/POST | `/auth/reset-password` | `auth/reset_password.html` | Token query param |
| — | POST | `/auth/logout` | Redirect `/` | Authenticated (CSRF) |
| ADM01 | GET/POST | `/admin/login` | `admin/login.html` | Anonymous (stricter rate limit) |

---

## 5. User Dashboard Routes (`A06–A15`) (Phase 5 — L2)

All routes require an authenticated `user` session (`curevita_session`).

| Page ID | Method | Path | Template | Notes |
|---|---|---|---|---|
| A06 | GET | `/dashboard` | `user/dashboard.html` | Summary cards & recent activity |
| A07 | GET/POST | `/dashboard/profile` | `user/profile.html` | Personal, academic & ORCID profile |
| A08 | GET | `/dashboard/applications` | `user/applications/list.html` | Filter by status/type |
| A09 | GET | `/dashboard/applications/{id}` | `user/applications/detail.html` | Answers, docs, status timeline |
| A10 | GET | `/dashboard/submissions` | `user/submissions.html` | Event abstracts/papers & publishing enquiries *(journals link out)* |
| A11 | GET | `/dashboard/payments` | `user/payments.html` | Fee info & manual status (`pending`/`paid`/`waived`) + receipt PDF |
| A12 | GET | `/dashboard/certificates` | `user/certificates.html` | Issued certificates & PDF download |
| A13 | GET | `/dashboard/documents` | `user/documents.html` | Uploaded documents management |
| A14 | GET | `/dashboard/notifications` | `user/notifications.html` | In-app notifications & preferences |
| A15 | GET | `/dashboard/support` | `user/support/list.html` | Support tickets list & create |
| A15 | GET | `/dashboard/support/{id}` | `user/support/detail.html` | Ticket thread, reply & close |
| — | GET | `/dashboard/affiliate` | `user/affiliate.html` | Level 3 Earn with Curevita portal |
| — | GET | `/dashboard/incubator` | `user/incubator.html` | Level 2 Incubator project tracker |
| — | GET | `/dashboard/health-results` | `user/health_results.html` | Level 3 saved opt-in results |

---

## 6. Admin Dashboard Routes (`ADM02–ADM27`) (Phase 6 — L2/L3)

All routes live under `/admin` and enforce server-side RBAC. Standard CRUD routes follow `/admin/{resource}`, `/admin/{resource}/new`, `/admin/{resource}/{id}`, `/admin/{resource}/{id}/edit`.

| Page ID | Path Prefix | Min Role | Notes |
|---|---|---|---|
| ADM02 | `/admin` | `editor` / `reviewer` | Stats & overview dashboard |
| ADM03 | `/admin/users` | `admin` | Role editing requires `super_admin` |
| ADM04 | `/admin/content` (`/pages`, `/menus`) | `editor` | Dynamic CMS & navigation |
| ADM05 | `/admin/banners` | `editor` | Homepage banners |
| ADM06 | `/admin/news` | `editor` | News & categories |
| ADM07 | `/admin/events` | `editor` | Events, registrations, abstracts, speakers, gallery, certificates |
| ADM08 | `/admin/internships` | `editor` | Programs, batches, enrollments, assessments, results, certificates |
| ADM09 | `/admin/laboratory` | `editor` | Services, enquiries, quotations |
| ADM10 | `/admin/publications` | `editor` | Services, packages, enquiries, book registrations |
| ADM11 | `/admin/journals` | `admin` | **Journal reference links only** (`curevitajournals.com`) |
| ~~ADM12~~ | ~~`/admin/manuscripts`~~ | **REMOVED** | Handled on `curevitajournals.com` |
| ADM13 | `/admin/books` | `editor` | Books (manual ISBN/DOI) & authors |
| ADM14 | `/admin/awards` | `editor` | Awards, categories, tracks, winners |
| ADM15 | `/admin/nominations` | `reviewer` | Document verification & approval/rejection |
| ADM16 | `/admin/collaboration` | `editor` | Partnership & MoU enquiries |
| ADM17 | `/admin/earn` | `admin` | Level 3: Affiliates, referrals, commissions, manual payouts |
| ADM18 | `/admin/testimonials` | `editor` | Approve & feature |
| ADM19 | `/admin/shop` | `editor` | Level 2: Products & categories |
| ADM20 | `/admin/incubator` | `editor` | Level 2: Startups, projects, mentors, milestones |
| ADM21 | `/admin/free-facilities` | `editor` | Level 3: Free resources |
| ADM22 | `/admin/payments` | `admin` | **Manual payment records** (`pending`/`paid`/`waived` + `reference_note`) |
| ADM23 | `/admin/emails` | `admin` | Email templates & test send |
| ADM24 | `/admin/contact` | `editor` | Contact messages |
| ADM25 | `/admin/reports` | `admin` | Analytics & CSV/Excel/PDF exports |
| ADM26 | `/admin/settings` | `super_admin` | Site settings, payment instructions, `journals_site_url` |
| ADM27 | `/admin/audit-logs` | `super_admin` | Read-only append-only audit log viewer |

---

*Keep this file synchronized with `app/views/` and [API_DOCUMENTATION.md](API_DOCUMENTATION.md).*
