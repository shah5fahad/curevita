# UI Wireframes & Layout Specifications – Curevita Research

**Project:** Curevita Research (<https://curevita.org>)
**Frontend Stack:** Jinja2 · Bootstrap 5 · Bootstrap Icons · jQuery · Mobile-first CSS
**Document Version:** v1.0 (Phase 0 Baseline)
**Last Updated:** 2026-12-23

This document provides structural wireframes for the core layouts across the **Public Website**, **Authentication**, **User Dashboard**, and **Admin Dashboard**. All pages reuse shared Jinja2 partials (`base.html`, header, nav, footer, cards, tables, pagination, alerts, form macros).

---

## 1. Design System & Responsive Breakpoints

| Token | Guideline |
|---|---|
| Grid | Bootstrap 5 12-column responsive container (`container-xl` for content, `container-fluid` for dashboards) |
| Breakpoints | Mobile `< 576px` · Tablet `576–991px` · Laptop `992–1199px` · Desktop `≥ 1200px` |
| Typography | Clean sans-serif stack (e.g., Inter / system-ui), base `16px`, strong H1–H3 hierarchy |
| Color Roles | Primary brand teal/navy (trust & science), Accent gold/amber (CTAs & awards), Neutral grays (surfaces), Semantic success/warning/danger |
| Accessibility | Semantic landmarks (`<header>`, `<nav>`, `<main>`, `<footer>`), skip-to-content link, visible focus rings, WCAG 2.1 AA contrast, proper `<label>` associations |
| External Links | All `curevitajournals.com` buttons display an external-link icon (`bi-box-arrow-up-right`) and open in a new tab with `rel="noopener noreferrer"` |

---

## 2. Public Layout Shell (`base.html`)

### 2.1 Desktop (≥ 992px)

```text
+-----------------------------------------------------------------------------+
| [Utility Bar]  info@curevita.org | ERP Login | Contact | [Login] [Register] |
+-----------------------------------------------------------------------------+
| [LOGO] Curevita   Home  About  R&D  Internships  Publishing  Books/Journals |
|        Research   Events  Awards  [Apply Now]                [Search icon]  |
+-----------------------------------------------------------------------------+
| [Secondary Bar]  CurevitaHelp | Collaboration | Earn | Testimonials | Shop  |
|                  Incubator | Free Facilities                                |
+-----------------------------------------------------------------------------+
|                                                                             |
|  [Breadcrumbs: Home > Module > Current Page]  (hidden on Home)              |
|  [Flash Alerts / Toast Container]                                           |
|                                                                             |
|                            {% block content %}                              |
|                                                                             |
+-----------------------------------------------------------------------------+
| [Newsletter Band]  Stay updated with conferences, awards & calls            |
|                    [ email@example.com               ] [ Subscribe ]        |
+-----------------------------------------------------------------------------+
| [Footer 4-Col]  Brand/Social | Quick Links | Journals (↗) | Contact/Legal  |
|                 Privacy · Terms · Refund Policy · Cookie Notice             |
+-----------------------------------------------------------------------------+
```

### 2.2 Mobile (< 992px)

```text
+-------------------------------+
| [LOGO] Curevita   [Search][≡] |
+-------------------------------+
| (Offcanvas drawer contains:   |
|  Primary Nav, Secondary Nav,  |
|  Utility Actions, Login/Reg)  |
+-------------------------------+
|     {% block content %}       |
|  (single-column stacked cards)|
+-------------------------------+
|   [Accordion Footer Links]    |
+-------------------------------+
```

---

## 3. Public Key Pages

### 3.1 Home Page (`P01` – `/`)

```text
+-----------------------------------------------------------------------------+
| HERO CAROUSEL / BANNER (dynamic from ADM05)                                 |
|  "Advancing Research, Publishing & Innovation"                              |
|  [ Explore Services ]   [ Apply Now ]   [ Visit Journals ↗ ]               |
+-----------------------------------------------------------------------------+
| QUICK ACCESS STRIP (4 cards)                                                |
|  [ R&D & Lab ]  [ Internships ]  [ Conferences ]  [ Awards ]               |
+-----------------------------------------------------------------------------+
| ABOUT CUREVITA (2-col: summary + key achievement counters)                  |
+-----------------------------------------------------------------------------+
| FEATURED JOURNALS (links out to curevitajournals.com ↗)                     |
|  [ FHIMA ↗ ] [ FERI ↗ ] [ CRIN ↗ ] [ CIBDI ↗ ] [ FAAI ↗ ]                  |
|  "Journals are hosted on curevitajournals.com — opens in a new tab"        |
+-----------------------------------------------------------------------------+
| LATEST BOOKS (4-col cover cards)        | UPCOMING EVENTS (3 cards + date) |
+-----------------------------------------------------------------------------+
| WRITING & PUBLISHING PACKAGES + CTA     | INCUBATOR (6 vertical badges)    |
+-----------------------------------------------------------------------------+
| TESTIMONIALS CAROUSEL (approved only)   | LATEST NEWS & NOTIFICATIONS (4)  |
+-----------------------------------------------------------------------------+
```

### 3.2 Listing & Directory Template (Books, Events, News, Programs, Lab, Shop)

```text
+-----------------------------------------------------------------------------+
| Page Header: Title + concise subtitle + primary CTA (if applicable)         |
+--------------------+--------------------------------------------------------+
| FILTERS SIDEBAR    | [Search input ............] [Sort: Newest v] (N found) |
| (collapse button   +--------------------------------------------------------+
|  on mobile)        | +------------+  +------------+  +------------+         |
|  [ ] Category      | | Image/Badge|  | Image/Badge|  | Image/Badge|         |
|  [ ] Status/Scope  | | Title      |  | Title      |  | Title      |         |
|  [ ] Date Range    | | Meta/Fee*  |  | Meta/Fee*  |  | Meta/Fee*  |         |
|  [ Apply ] [Reset] | | [View →]   |  | [View →]   |  | [View →]   |         |
|                    | +------------+  +------------+  +------------+         |
|                    | (repeat rows — 12 or 20 items per page)                |
|                    |               [ «  1  2  3  …  7  » ]                  |
+--------------------+--------------------------------------------------------+
* Fees displayed strictly as informational amounts (e.g., "Fee: ₹1,500 (offline)").
```

### 3.3 Journal Directory (`P06`/`P45` – `/journals`)

```text
+-----------------------------------------------------------------------------+
| Curevita Journals Portfolio                                                 |
| [Info Banner] Hosted externally at curevitajournals.com (no login shared). |
+-----------------------------------------------------------------------------+
| +-------------------------------------------------------------------------+ |
| | [FHIMA]  Frontiers of Health Innovations and Medical Advances           | |
| | Scope summary paragraph...                                              | |
| | [Visit Journal ↗] [Submit Paper ↗] [Guidelines ↗] [Peer Review ↗]       | |
| | [Current Issue ↗] [Archive ↗] [Editorial Board ↗]                       | |
| +-------------------------------------------------------------------------+ |
| (Repeated for FERI, CRIN, CIBDI, FAAI — all URLs loaded from ADM11 DB)      |
+-----------------------------------------------------------------------------+
```

### 3.4 Multi-Step Application / Enquiry Form (`P09`, `P24`, `P42`, `P70`)

```text
+-----------------------------------------------------------------------------+
| Apply: Award Nomination  (Fee info: ₹1,500 INR — paid offline after submit) |
| Progress: (1) Applicant ── (2) Details ── (3) Documents ── (4) Review       |
+-----------------------------------------------------------------------------+
| Card Body:                                                                  |
|  Field Label *   [ input / select / textarea                      ]         |
|                  (inline validation error message)                          |
|  Supporting Doc  [ Dropzone / Choose File (PDF, DOCX · max 10 MB) ]         |
|                  Uploaded: cv.pdf (471 KB)  [Remove]                        |
|  [ ] Declaration checkbox (accuracy, authorization, terms)                  |
+-----------------------------------------------------------------------------+
| [ ← Previous ]                        [ Save Draft ]  [ Next / Submit → ]   |
+-----------------------------------------------------------------------------+
```

### 3.5 Free Health Assessment & Unified Report (`P111–P117`)

```text
+-----------------------------------------------------------------------------+
| [Educational Disclaimer Alert] Not a medical diagnosis or treatment advice. |
+------------------------------------+----------------------------------------+
| Calculator Form                    | Instant Result Card (stateless)        |
|  Height (cm)  [ 170   ]            |  BMI:  23.5                            |
|  Weight (kg)  [  68   ]            |  Category:  [ Normal Range ]           |
|  [ Calculate ]                     |  Visual Gauge: [---•-------]           |
|  [ ] Save to my account (opt-in)   |  [ Copy Summary ] [ Print / PDF ]      |
|      (logged-in users only)        |  [ Add to Unified Health Report ]      |
+------------------------------------+----------------------------------------+
```

---

## 4. Authentication Layout (`A01–A05`, `ADM01`)

Centered clean card layout without clutter:

```text
+-----------------------------------------------------------------------------+
|                     [LOGO] Curevita Research                                |
|          +-----------------------------------------------+                  |
|          |  Sign In  (or Register / Verify OTP / Reset)  |                  |
|          |  Email     [ user@example.com              ]  |                  |
|          |  Password  [ ••••••••••••       [eye icon] ]  |                  |
|          |            Forgot password?                   |                  |
|          |  [             Sign In                     ]  |                  |
|          |  Don't have an account? Register              |                  |
|          +-----------------------------------------------+                  |
|                  ← Back to curevita.org                                     |
+-----------------------------------------------------------------------------+
```

`ADM01` (`/admin/login`) uses a distinct subtle dark-accent header labeled **"Administration Portal"** to avoid confusion with public user login.

---

## 5. User Dashboard Layout (`A06–A15` – `/dashboard/...`)

```text
+-----------------------------------------------------------------------------+
| [LOGO] Curevita Dashboard          [Search] [Bell (3)] [Avatar · Name v]   |
+-----------------------+-----------------------------------------------------+
| SIDEBAR (collapse on  | Welcome back, Dr. R. Verma                          |
| mobile to top drawer) |                                                     |
|                       | +----------+ +----------+ +----------+ +----------+ |
| ▸ Overview (A06)      | | Apps: 3  | | Pending  | | Certs: 2 | | Alerts:3 | |
|   My Profile (A07)    | | Active   | | Fee: 1   | | Issued   | | Unread   | |
|   Applications (A08)  | +----------+ +----------+ +----------+ +----------+ |
|   Submissions (A10)   |                                                     |
|   Payments (A11)      | Recent Applications                                 |
|   Certificates (A12)  | +-------------------------------------------------+ |
|   Documents (A13)     | | Ref No          | Type       | Status   | Act   | |
|   Notifications (A14) | | CRN-AWD-2026-45 | Award Nom. | [Review] | View  | |
|   Support (A15)       | | CRN-EVT-2026-12 | Conference | [Paid]   | View  | |
| ───────────────────── | +-------------------------------------------------+ |
|   Incubator (L2)      |                                                     |
|   Affiliate (L3)      | [Info] Journal manuscripts are tracked on           |
|   Journals ↗          | curevitajournals.com → [Open Portal ↗]              |
+-----------------------+-----------------------------------------------------+
```

### Application Detail (`A09` – `/dashboard/applications/{id}`)

- **Header:** Reference number, application title, status pill badge, submitted date.
- **Status Timeline (vertical stepper):** `Draft → Submitted → Under Review → Decision → Completed` with timestamps & reviewer notes.
- **Fee Card (if applicable):** Amount, currency, current manual payment status (`pending` / `paid` / `waived`), official offline payment instructions + fraud warning, receipt PDF download when verified.
- **Submitted Answers & Uploaded Documents:** Read-only summary with permission-checked download links.

---

## 6. Admin Dashboard Layout (`ADM02–ADM27` – `/admin/...`)

### 6.1 Shell & Overview (`ADM02`)

```text
+-----------------------------------------------------------------------------+
| [Curevita Admin]                 [Environment Badge] [Quick Search] [Admin] |
+-----------------------+-----------------------------------------------------+
| ADMIN SIDEBAR         | Platform Overview                                   |
|  Dashboard (ADM02)    | +-----------+ +-----------+ +----------+ +--------+ |
|  ── Content ──        | | Users:412 | | Apps: 89  | | Pending  | | Open   | |
|  CMS & Menus (04)     | |           | | 14 new    | | Fees: 11 | | Tkts:4 | |
|  Banners (05)         | +-----------+ +-----------+ +----------+ +--------+ |
|  News (06)            |                                                     |
|  Testimonials (18)    | +-------------------------+ +---------------------+ |
|  Contact (24)         | | Chart: Applications /mo | | Chart: Fee Status   | |
|  ── Operations ──     | +-------------------------+ +---------------------+ |
|  Events (07)          |                                                     |
|  Internships (08)     | Needs Attention Queue                               |
|  Laboratory (09)      |  • 6 nominations awaiting review                    |
|  Publications (10)    |  • 11 manual payment records pending verification   |
|  Journals (11)*       |  • 3 contact messages unresolved                    |
|  Books (13)           |                                                     |
|  Awards / Nom (14-15) | * ADM12 Manuscript Management intentionally omitted |
|  Collaboration (16)   |                                                     |
|  ── Finance/Sys ──    |                                                     |
|  Payment Recs (22)    |                                                     |
|  Emails (23)          |                                                     |
|  Reports (25)         |                                                     |
|  Users (03)           |                                                     |
|  Settings (26)        |                                                     |
|  Audit Logs (27)      |                                                     |
+-----------------------+-----------------------------------------------------+
```

### 6.2 Reusable Admin CRUD List Pattern

```text
+-----------------------------------------------------------------------------+
| Nominations Review (ADM15)                       [ Export CSV v ] [ + New ] |
+-----------------------------------------------------------------------------+
| [ Search ref/name... ]  [ Status: All v ]  [ Award: All v ]   [ Filter ]    |
+-----------------------------------------------------------------------------+
| [ ] | Ref No          | Applicant     | Category     | Fee    | Status |Act |
| [ ] | CRN-AWD-26-0045 | Dr. R. Verma  | Young Sci.   | [Paid] | Review |... |
| [ ] | CRN-AWD-26-0046 | Inst. ABC     | Best College | [Pend] | Submit |... |
+-----------------------------------------------------------------------------+
| Showing 1–20 of 84                                   [ «  1  2  3  4  5 » ] |
+-----------------------------------------------------------------------------+
```

### 6.3 Manual Payment Record Verification Modal (`ADM22`)

```text
+------------------------------------------------------+
| Update Payment Record · CRN-PAY-2026-0088        [X] |
+------------------------------------------------------+
| Linked Item:   Award Nomination (CRN-AWD-2026-0045)  |
| Amount:        ₹1,500.00 INR                         |
| Current:       [ Pending ]                           |
|                                                      |
| New Status *   ( ) Pending  (•) Paid  ( ) Waived     |
| Reference Note * (required for Paid / Waived)        |
| [ Bank ref #123456, NEFT received 2026-12-10       ] |
| Attach Receipt PDF (optional)  [ Choose File ]       |
|                                                      |
| [i] This action is audit-logged & emails the user.   |
+------------------------------------------------------+
|                        [ Cancel ]  [ Save Changes ]  |
+------------------------------------------------------+
```

---

## 7. Reusable Template Components Checklist

| Partial / Macro | Location | Used In |
|---|---|---|
| Base & zone layouts | `templates/base.html`, `user/base_user.html`, `admin/base_admin.html` | All pages |
| Navigation & footer | `templates/components/_header.html`, `_nav.html`, `_footer.html` | Public |
| Breadcrumbs & alerts | `templates/components/_breadcrumbs.html`, `_flash.html` | All zones |
| Data cards & badges | `templates/components/_card.html`, `_status_badge.html` | Listings, Dashboards |
| Filters & pagination | `templates/components/_filters.html`, `_pagination.html` | Listings, Admin CRUD |
| Form macros | `templates/components/_forms.html` | Enquiries, Apply Now, Admin |
| Confirm & modal shells | `templates/components/_modal.html` | Admin actions, deletes |
| External journal button | `templates/components/_external_link.html` | Home, Journals, Apply Now, Free |
| Error pages | `templates/errors/403.html`, `404.html`, `500.html` | Global error handlers |
