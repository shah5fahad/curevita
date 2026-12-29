# Curevita Research Website --- Production Development Plan

**Project:** Curevita Research Innovative Autonomous Organization
(CRIAO)\
**Primary domain:** `https://curevita.org`\
**Document type:** Page-wise product, engineering, security, and
delivery backlog\
**Status:** Development specification\
**Technology:** Python, FastAPI, HTML5, CSS3, JavaScript, jQuery

------------------------------------------------------------------------

## 1. Project objective

Build a production-ready, responsive Curevita Research website from the
supplied 44-page website draft. The public website should explain the
organization's research, laboratory, publication, training, conference,
award, collaboration, incubator, shop, and free-facility offerings.
Visitors should be able to submit enquiries and applications through
secure, first-party website forms.

This document translates the supplied draft into implementable pages,
route definitions, shared templates, reusable styles, form workflows,
database entities, security controls, and delivery tasks. It is a
development plan, not a claim that every business policy, price,
accreditation, partnership, journal status, or external link in the
draft has been independently verified.

### Scope boundaries

-   Build the Curevita public website and its first-party
    enquiry/application workflows.
-   Build a secure administrative area to review and manage submissions
    and website content.
-   Keep ERP, journal platform, shop checkout, and external partner
    systems as integrations/links unless separately commissioned.
-   Do not expose a login or dashboard link unless its destination and
    ownership are confirmed.
-   Implement the four-module health assessment in a later phase, as the
    source draft explicitly labels it "Implement in latter".
-   Do not implement medical diagnosis or treatment recommendations.
    Health tools must be educational, privacy-conscious, validated, and
    reviewed before launch.

------------------------------------------------------------------------

## 2. Source-derived website inventory

The draft's first-page navigation identifies these primary destinations:

-   Home
-   About Us
-   R&D & Lab Solutions
-   Internships & Certifications
-   Writing & Publication
-   Books & Journals
-   Conference & Events
-   Awards
-   Apply Now
-   ERP Dashboard Login (utility action)

The secondary navigation identifies:

-   CurevitaHelp
-   Collaboration
-   Earn with Curevita
-   Testimonials
-   Shop Books & Journals
-   Technology Business Incubator
-   Free Facilities

The 44-page draft also contains these distinct content areas and
workflows:

1.  Organization overview, leadership, advisory councils, and
    institutional relationships.
2.  Research and development, bioanalytical laboratories, drug
    discovery, pharmacovigilance, advanced sample analysis, laboratory
    equipment, chemicals, reagents, and diagnostics.
3.  Internships, projects, training, certifications, and academic
    assessments.
4.  Writing, editing, book and paper publishing, multiformat/audio
    publishing, pricing/package visuals, and enquiry/registration forms.
5.  Author spotlight, published book links, journal portfolio, and
    journal descriptions.
6.  Conferences, workshops, upcoming event categories, and event
    submissions.
7.  Awards, award categories, subject tracks, Honorary Doctorate Award
    2026, nomination fee information, and nomination application.
8.  News and notification portal, institution profile, notices, events,
    advertisements, brochures, and banner submission.
9.  CurevitaHelp career/research updates and ByteBio institutional
    promotion plans.
10. Curevita Shop and external marketplace/book links.
11. Collaboration for laboratories, industrial visits,
    colleges/universities, hospitals/medical colleges, and diagnostic
    centres; MoU tiers.
12. Earn with Curevita opportunities for faculty, research scholars, and
    students.
13. Testimonials.
14. Translational Technology Business Incubator (CBAT-TBI), six
    verticals, facilities, support pillars, incubation stages, and KPIs.
15. Free facilities, newsletters, mentorship, open-access
    reading/submission, and a later health-assessment module.

**Important source locations:** The navigation and top-level utility
links appear on PDF page 1. About and leadership are on pages 2--3.
Laboratory services are on pages 3--5. Internships are on pages 5--6.
Publishing services and the detailed multi-section enquiry form are on
pages 6--17. Journal portfolio is on pages 17--18. Conference and awards
content is on pages 18--22. News submission mockups and news overview
are on pages 22--24. CurevitaHelp is on pages 25--28. Shop is on page
29. Collaboration is on pages 30--32. Earn with Curevita is on pages
32--36. Testimonials are on pages 36--37. Incubator content is on pages
37--40. Free facilities and the health-assessment concept are on pages
41--44.

------------------------------------------------------------------------

## 3. Recommended architecture

Use a modular monolith initially. It is easier to deploy, test, and
maintain than premature microservices, while keeping clear module
boundaries so high-volume capabilities can be extracted later.

### Backend

-   Python 3.12+ (pin the exact supported minor version in deployment).
-   FastAPI for routing and dependency injection.
-   Pydantic v2 for request validation and settings.
-   SQLAlchemy 2.x for ORM and database access.
-   Alembic for database migrations.
-   PostgreSQL for production.
    background-job coordination.
-   Jinja2 templates for server-rendered HTML pages.
-   `python-multipart` for multipart form and file handling.
-   `itsdangerous` or an equivalent reviewed mechanism for signed
    one-time tokens where needed.
-   A maintained password-hashing library using Argon2id.
    processing, or notifications require durable retries. FastAPI
    in-process background tasks are not a durable job queue.

### Frontend

-   Semantic HTML5 and Jinja2.
-   Common stylesheet: `app/static/css/base.css`.
-   Page/module stylesheets loaded only when needed.
-   Vanilla JavaScript for core behavior; jQuery for delegated events,
    progressive enhancement, and existing plugin compatibility.
-   Bootstrap may be used as a CSS/UI dependency if selected by the
    implementation team, but it is not mandatory in the requested stack.
-   Avoid putting business logic or security decisions in browser
    JavaScript.

### Runtime and operations

-   Uvicorn behind a production reverse proxy (Nginx or managed
    ingress).
-   HTTPS only; secure cookies; HSTS after HTTPS deployment is verified.
-   Environment-based configuration and secret manager in production.
-   lint, type checks, unit tests, integration tests,
    dependency/security checks, migration check, build.
-   Separate development, staging, and production environments.
-   Centralized structured logs, error monitoring, health/readiness
    endpoints, database backups, and restore drills.

### Request lifecycle

1.  Browser requests a page.
2.  FastAPI router checks access requirements and loads required data.
3.  Service layer executes business rules.
4.  Repository/SQLAlchemy layer reads or writes the database.
5.  Jinja2 renders the page using `base.html` and page template.
6.  Browser JavaScript enhances the page without replacing server-side
    validation.
7.  Form POST is validated, authorized, persisted, and assigned a
    reference number.
8.  User receives a safe success/error response; internal errors are
    logged without leaking secrets or stack traces.

------------------------------------------------------------------------

## 4. Suggested project structure

``` text
curevita/
├── app/
│   ├── main.py
│   ├── core/
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── security.py
│   │   ├── csrf.py
│   │   ├── rate_limit.py
│   │   ├── logging.py
│   │   ├── email.py
│   │   └── exceptions.py
│   ├── dependencies/
│   │   ├── auth.py
│   │   ├── database.py
│   │   └── permissions.py
│   ├── models/
│   │   ├── user.py
│   │   ├── role.py
│   │   ├── content.py
│   │   ├── enquiry.py
│   │   ├── application.py
│   │   ├── publication.py
│   │   ├── event.py
│   │   ├── award.py
│   │   ├── news.py
│   │   ├── partnership.py
│   │   ├── upload.py
│   │   └── audit_log.py
│   ├── schemas/
│   │   ├── common.py
│   │   ├── auth.py
│   │   ├── enquiry.py
│   │   ├── publication.py
│   │   ├── event.py
│   │   ├── award.py
│   │   ├── news.py
│   │   └── partnership.py
│   ├── repositories/
│   │   ├── users.py
│   │   ├── content.py
│   │   ├── enquiries.py
│   │   └── submissions.py
│   ├── services/
│   │   ├── auth_service.py
│   │   ├── enquiry_service.py
│   │   ├── publication_service.py
│   │   ├── event_service.py
│   │   ├── award_service.py
│   │   ├── news_service.py
│   │   ├── partnership_service.py
│   │   ├── upload_service.py
│   │   └── notification_service.py
│   ├── routers/
│   │   ├── public/
│   │   │   ├── pages.py
│   │   │   ├── about.py
│   │   │   ├── laboratory.py
│   │   │   ├── internships.py
│   │   │   ├── publishing.py
│   │   │   ├── journals.py
│   │   │   ├── conferences.py
│   │   │   ├── awards.py
│   │   │   ├── news.py
│   │   │   ├── curevita_help.py
│   │   │   ├── shop.py
│   │   │   ├── collaboration.py
│   │   │   ├── earn.py
│   │   │   ├── testimonials.py
│   │   │   ├── incubator.py
│   │   │   └── facilities.py
│   │   ├── forms/
│   │   │   ├── enquiries.py
│   │   │   ├── applications.py
│   │   │   ├── publications.py
│   │   │   ├── events.py
│   │   │   ├── awards.py
│   │   │   ├── news_submissions.py
│   │   │   └── partnerships.py
│   │   ├── auth/
│   │   │   └── routes.py
│   │   ├── admin/
│   │   │   ├── dashboard.py
│   │   │   ├── enquiries.py
│   │   │   ├── submissions.py
│   │   │   ├── content.py
│   │   │   ├── users.py
│   │   │   └── audit.py
│   │   └── system.py
│   ├── templates/
│   │   ├── base.html
│   │   ├── components/
│   │   │   ├── _header.html
│   │   │   ├── _primary_nav.html
│   │   │   ├── _secondary_nav.html
│   │   │   ├── _footer.html
│   │   │   ├── _breadcrumbs.html
│   │   │   ├── _flash_messages.html
│   │   │   ├── _form_errors.html
│   │   │   └── _pagination.html
│   │   ├── pages/
│   │   │   ├── home.html
│   │   │   ├── about.html
│   │   │   ├── laboratory.html
│   │   │   ├── internships.html
│   │   │   ├── publishing.html
│   │   │   ├── journals.html
│   │   │   ├── conferences.html
│   │   │   ├── awards.html
│   │   │   ├── news_list.html
│   │   │   ├── news_detail.html
│   │   │   ├── curevita_help.html
│   │   │   ├── shop.html
│   │   │   ├── collaboration.html
│   │   │   ├── earn.html
│   │   │   ├── testimonials.html
│   │   │   ├── incubator.html
│   │   │   ├── facilities.html
│   │   │   ├── contact.html
│   │   │   ├── privacy.html
│   │   │   ├── terms.html
│   │   │   └── 404.html
│   │   ├── forms/
│   │   │   ├── contact_form.html
│   │   │   ├── lab_enquiry_form.html
│   │   │   ├── internship_application_form.html
│   │   │   ├── writing_enquiry_form.html
│   │   │   ├── book_registration_form.html
│   │   │   ├── event_registration_form.html
│   │   │   ├── award_nomination_form.html
│   │   │   ├── news_submission_form.html
│   │   │   ├── partnership_form.html
│   │   │   └── incubator_application_form.html
│   │   ├── auth/
│   │   │   ├── login.html
│   │   │   ├── forgot_password.html
│   │   │   └── reset_password.html
│   │   └── admin/
│   │       ├── base_admin.html
│   │       ├── dashboard.html
│   │       ├── enquiry_list.html
│   │       ├── submission_detail.html
│   │       ├── content_list.html
│   │       └── user_list.html
│   └── static/
│       ├── css/
│       │   ├── base.css
│       │   ├── components.css
│       │   ├── forms.css
│       │   ├── admin.css
│       │   └── pages/
│       │       ├── home.css
│       │       ├── publishing.css
│       │       ├── awards.css
│       │       └── health-assessment.css
│       ├── js/
│       │   ├── base.js
│       │   ├── forms.js
│       │   ├── navigation.js
│       │   ├── uploads.js
│       │   └── pages/
│       ├── images/
│       ├── documents/
│       └── favicon/
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── security/
│   └── e2e/
├── scripts/
├── .env.example
├── .gitignore
├── alembic.ini
├── compose.yaml
├── pyproject.toml
├── README.md
└── SECURITY.md
```

Keep route handlers thin. Put validation in Pydantic schemas, business
rules in services, persistence in repositories, and presentation in
Jinja2 templates.

------------------------------------------------------------------------

## 5. Shared layout: `base.html`, `base.css`, and common components

### Task 5.1 --- Create `base.html`

`base.html` is the single public layout inherited by every public page.

Required blocks:

-   `title`
-   `meta_description`
-   `canonical_url`
-   `extra_head`
-   `body_class`
-   `content`
-   `extra_css`
-   `extra_js`

Include:

-   Responsive viewport and UTF-8 metadata.
-   SEO title and description blocks.
-   Favicon and organization branding.
-   Header/utility bar.
-   Primary navigation.
-   Secondary navigation.
-   Breadcrumb component where applicable.
-   Main content landmark.
-   Footer.
-   Flash-message region for server-side form outcomes.
-   CSRF token mechanism for every state-changing form.
-   Accessible skip-to-content link.
-   Consent/privacy link as appropriate.
-   Versioned static asset URLs.

Do not put page-specific markup inside `base.html`. Use template
inheritance and includes.

### Task 5.2 --- Create `base.css`

Define design tokens using CSS custom properties:

-   Brand primary, secondary, accent, text, muted, surface, border,
    success, warning, and error colors.
-   Font family, font sizes, line heights, font weights.
-   Container widths and spacing scale.
-   Border radius, shadows, z-index layers.
-   Responsive breakpoints.

Common styles:

-   Global reset and box sizing.
-   Body, headings, links, buttons, lists, images.
-   Responsive page container and grid.
-   Header, utility bar, both navigation rows, mobile menu.
-   Footer columns and legal links.
-   Cards, badges, breadcrumbs, tables.
-   Form controls, validation messages, help text, upload dropzone.
-   Alerts, flash messages, loading states, empty states.
-   Accessible focus rings and reduced-motion behavior.

Use mobile-first responsive CSS. Do not use fixed widths for page
content. Keep contrast at WCAG AA where practical.

### Task 5.3 --- Create common JavaScript

`base.js`: - Mobile navigation toggle. - Accessible dropdown behavior. -
Dismissible alerts. - Back-to-top behavior if included. - No secret,
authorization, or validation logic.

`forms.js`: - Client-side convenience validation. - Submit button
loading/disable state. - Character counters. - Conditional form
fields. - Confirmation prompts for destructive actions. - Preserve
server-side validation as authoritative.

`uploads.js`: - Client-side size/type feedback. - Multiple-file count
display. - Upload progress only if the backend endpoint supports it. -
Never trust browser-provided MIME type or filename.

`navigation.js`: - Active route highlighting. - Keyboard navigation and
mobile menu interactions.

------------------------------------------------------------------------

## 6. Public route and page specification

Use trailing-slash conventions consistently. The route list below is the
proposed canonical URL structure. If a route is renamed, add a permanent
redirect and update navigation/canonical metadata.

### 6.1 Home

  Item       Specification
  ---------- ----------------------------------------------------
  Page       Home
  GET        `GET /`
  Template   `pages/home.html`
  CSS        `pages/home.css`
  Purpose    Overview and navigation into all Curevita services

Page sections/tasks: 1. Hero with Curevita Research / CRIAO identity and
clear primary calls to action. 2. Short organization introduction. 3.
Service cards: research/lab, internships/certifications,
writing/publication, books/journals, conferences/events, awards. 4.
CurevitaHelp and institutional collaboration highlights. 5. Upcoming
events and latest news previews. 6. Featured journals. 7. Author
spotlight / published books. 8. Incubator and innovation highlights. 9.
Testimonials preview. 10. Free facilities highlight. 11. Contact/enquiry
CTA.

Data should be database-driven where content changes regularly. Add
empty states when there are no events/news items.

### 6.2 About Us

  Item       Specification
  ---------- --------------------
  GET        `GET /about`
  Template   `pages/about.html`

Sections: - Organization mission and overview. - Research, publication,
conferences, FDPs, internships, and laboratory solutions. - Executive
Board. - National Advisory Council. - International Advisory Council. -
National and international collaborations / MoUs.

Tasks: 1. Create reusable leadership profile model and component. 2. Add
image, name, designation, biography, and display order fields. 3. Add
optional external profile links. 4. Admin approval before publishing
profile changes. 5. Do not represent a relationship, endorsement,
accreditation, or MoU as verified unless the organization has approved
the evidence.

### 6.3 R&D and Laboratory Solutions

  Item       Specification
  ---------- ----------------------------------
  GET        `GET /research-development`
  GET        `GET /laboratory-solutions`
  POST       `POST /forms/laboratory-enquiry`
  Template   `pages/laboratory.html`
  Form       `forms/lab_enquiry_form.html`

Sections: - Research and development. - Biologics bioanalytical
laboratory. - Small molecule bioanalytical laboratory. - Biomarker
solutions. - Disciplines covered. - Drug discovery, cheminformatics, and
pharmacovigilance. - Advanced sample analysis: microscopy, spectroscopy,
and NMR. - Laboratory solutions: equipment, chemicals/reagents,
diagnostics. - Laboratory service terms and conditions. - Enquiry
contact.

Form fields: - Full name. - Organization/institution. - Email. -
Phone. - Country. - Service category. - Sample/analysis description
(avoid collecting patient-identifiable data). - Expected timeline. -
Additional notes. - Consent to be contacted.

Tasks: 1. Store enquiry and status (`new`, `in_review`, `quoted`,
`closed`, `rejected`). 2. Generate a non-sequential public reference
number. 3. Send acknowledgement email and notify authorized staff. 4.
Restrict access to uploaded technical documents. 5. Display laboratory
terms near the form and require acknowledgement if legal approves.

### 6.4 Internships and Certifications

  Item       Specification
  ---------- ------------------------------------------
  GET        `GET /internships-certifications`
  GET        `GET /apply/internship`
  POST       `POST /forms/internship-application`
  Template   `pages/internships.html`
  Form       `forms/internship_application_form.html`

Sections: - Hands-on internships. - Projects, work, training, and
certifications. - Career-driven certification tracks: biotechnology,
microbiology, data science, AI, clinical research, bioinformatics,
regulatory affairs. - Smart academic assessments. - Eligibility and
supported academic backgrounds. - Program duration, delivery mode, fees,
and availability (admin-managed; do not invent values).

Form fields: - Applicant name, email, mobile. - Institution,
course/degree, specialization, year/semester. - Preferred program. -
Preferred mode and availability. - Resume/CV upload (optional or
required according to program). - Relevant experience and motivation. -
Consent and declaration.

Tasks: 1. Save application and documents. 2. Create application
reference. 3. Prevent duplicate submissions for the same program/email
within a configurable window. 4. Provide status tracking only after a
secure verification flow is designed. 5. Admin workflow: review,
shortlist, request information, accept, reject, close.

### 6.5 Writing and Publication

  Item       Specification
  ---------- -----------------------------------
  GET        `GET /writing-publication`
  GET        `GET /apply/writing-enquiry`
  POST       `POST /forms/writing-enquiry`
  Template   `pages/publishing.html`
  Form       `forms/writing_enquiry_form.html`

Sections: - Book writing, paper writing, editing, formatting. -
Manuscript writing and drafting. - Literature reviews and synthesis. -
Thesis/dissertation support, with explicit authorship-integrity
boundaries. - Substantive/developmental editing. - Copyediting and
proofreading. - Grant and research proposals. - Conference proceedings
and edited books. - Multiformat book publishing: print, audio, video,
interactive eBooks. - Author contribution and recognition. - Global
indexing information as approved by the organization. - Publication
ethics and workflow. - Package comparison tables/cards from the supplied
draft.

Form structure based on the mockup on PDF pages 14--16:

**Section A --- Applicant information** - Full name (required). -
Designation/academic position. - Organization/institution. -
Department. - Email (required). - Mobile/WhatsApp (required). -
Country. - ORCID (optional).

**Section B --- Required service** - Research paper writing. - Review
paper writing. - Book/textbook writing. - Thesis/manuscript support. -
ISBN e-book publishing. - Hardcover/paperback publishing. - Audio book
publishing. - Package tier (where relevant) and notes.

**Section C --- Research paper/book details** - Proposed title/research
topic (required). - Subject/academic discipline. - Other discipline text
when selected. - Publication type: research paper, review article, book,
edited book, other. - Other publication type details. - Number of
authors/contributors and ORCIDs. - Expected number of pages. -
Manuscript status: complete, not complete, work in progress. - Expected
submission/publication timeline.

**Section D --- Additional requirements** - Formatting style, target
journal, indexing requirements, chapter outline, and instructions.

**Section E --- Documents** - Manuscript/book proposal. -
Abstract/synopsis. - Author profile/CV. - Other supporting documents. -
Multiple-file upload with configurable count/size/type limits.

**Section F --- Declaration and consent** - Information accuracy. -
Applicant owns or is authorized to submit the work. - Enquiry subject to
assessment, service availability, quotation, and agreement. - Consent to
be contacted. - Typed digital signature and date.

Tasks: 1. Use a multi-step accessible form with server-side persistence
only on final submission unless draft-saving is explicitly required. 2.
Validate conditional fields server-side. 3. Store files outside the
public static directory. 4. Keep the quote and acceptance as a separate
documented workflow; do not treat form submission as a contract. 5. Add
admin review, quote preparation, status tracking, and email
notifications. 6. Preserve academic integrity: the service description
must not promise ghostwriting that misrepresents student authorship.
Legal/editorial policy must approve wording.

### 6.6 Books and Journals

  -----------------------------------------------------------------------
  Item                                Specification
  ----------------------------------- -----------------------------------
  GET                                 `GET /books-journals`

  GET                                 `GET /books`

  GET                                 `GET /journals`

  GET                                 `GET /journals/{journal_slug}`

  Template                            `pages/journals.html` and reusable
                                      book listing/detail templates
  -----------------------------------------------------------------------

Sections: - Book publishing overview. - Book packages and audio
publishing package. - Author spotlight. - Published books with verified
external store links and DOI links. - Curevita Journal portfolio: -
FHIMA --- Frontiers of Health Innovations and Medical Advances. - FERI
--- Frontiers in Environmental Revolutionary Innovation. - CRIN ---
Curevita Research International Nexus. - CIBDI --- Curevita Innovation
of BioData Intelligence. - FAAI --- Frontiers of Agri & Animal
Innovation. - Journal scope, submission guidance, peer-review policy,
editorial information, publication ethics, fees, and contact details.

Tasks: 1. Create journal and book content models. 2. Add journal detail
pages with scope, aims, author guidelines, editorial board, policies,
and submission CTA. 3. Link to external journal submission systems only
after URLs are confirmed. 4. External links must be admin-managed and
checked before publication. 5. Do not claim Scopus indexing or any
indexing status without current evidence and approval. 6. Ensure fee and
package tables are date-effective and admin-editable.

### 6.7 Conferences and Events

  Item   Specification
  ------ ----------------------------------
  GET    `GET /conferences-events`
  GET    `GET /events`
  GET    `GET /events/{event_slug}`
  GET    `GET /apply/event`
  POST   `POST /forms/event-registration`

Sections: - Conference organization. - Workshop management. - Abstract
and paper submission management. - Speaker coordination. - Publication
support for journals/proceedings. - Upcoming event categories: National
Science Day, Management Day, SDGs, health science, environmental
science, agriculture, animal husbandry, biodata intelligence/AI, talent
hunt, awards, seminars/webinars.

Tasks: 1. Build event listing and event detail pages. 2. Event fields:
title, slug, summary, description, event type, venue/mode, start/end
date, registration deadline, capacity, fee (if any), status, banner,
organizer contact. 3. Registration form fields: participant name, email,
phone, institution, designation, participant category, event selection,
paper/abstract interest, accessibility/dietary notes only if
operationally needed, consent. 4. Prevent overbooking using a database
transaction and capacity check. 5. Send registration confirmation with
reference number. 6. Admin can publish, update, cancel, close
registration, export attendees, and send event updates.

### 6.8 Awards and Nominations

  Item   Specification
  ------ --------------------------------
  GET    `GET /awards`
  GET    `GET /awards/{award_slug}`
  GET    `GET /apply/award-nomination`
  POST   `POST /forms/award-nomination`

Sections: - Award overview and purpose. - Award benefits and
recognition. - Researcher/academic award categories. -
Institution/organization award categories. - Subject tracks. - Honorary
Doctorate Award 2026 information as a dated campaign. - Nomination
instructions and deadline. - Fee disclosure where applicable.

Honorary Doctorate Award content in the source draft includes categories
such as D.Litt., D.Sc., L.H.D./DHL, LL.D., D.B.A./D.C.S., Ed.D./Ped.D.,
D.P.S./D.C.L., D.F.A./D.Mus., and D.Div./D.D. The source describes a
base fee of ₹20,000 for Indian nationals and USD 888 for international
applicants, and a deadline of 20 December 2026. These are
campaign-specific source values and must be confirmed by the
organization before being displayed or accepted by a payment workflow.

Tasks: 1. Store award campaigns separately from nominations. 2. Build
nomination form: nominee details, nominator details,
award/category/track, achievements, citations/evidence, supporting
documents, consent, declaration. 3. Support self-nomination and
third-party nomination only if policy allows. 4. Keep sensitive
nomination documents private. 5. Admin review workflow: submitted,
screening, clarification_requested, shortlisted, approved, declined,
withdrawn. 6. If payment is required, create a separate payment
integration task; never trust a client-supplied amount or mark an
application paid based only on a redirect. 7. Publish winners only with
explicit approval and consent.

### 6.9 News and Notifications

  Item   Specification
  ------ -------------------------------
  GET    `GET /news`
  GET    `GET /news/{news_slug}`
  GET    `GET /notifications`
  GET    `GET /submit-news`
  POST   `POST /forms/news-submission`

Public page: - Latest news. - Upcoming events. - News categories and
search. - News detail with publication date and official
source/reference. - Pagination and archive.

Institutional submission mockup on PDF pages 23--24 suggests three
submission categories: - News & Notification. - Events & Seminars. -
Advertise & Promote.

Institution profile fields: - Institution type. - Institution name. -
Official email. - Contact number. - Official website. - City and state.

Notice/event fields: - Headline/title. - Notice category. - Publish
date. - Last date/deadline. - Official circular/PDF URL. - Detailed
content. - Optional brochure, circular PDF, or creative banner. -
Authorized representative declaration.

Tasks: 1. Require institutional email verification before publishing
privileges. 2. New submissions must enter moderation; never publish
directly. 3. Validate all external URLs and prevent unsafe schemes. 4.
Uploads must be scanned and stored privately until approved. 5. Admin
moderation: pending, needs_changes, approved, rejected, published,
expired. 6. Advertisement submissions require a separate commercial
review and approved pricing/terms.

### 6.10 CurevitaHelp

  Item   Specification
  ------ ------------------------------------
  GET    `GET /curevita-help`
  GET    `GET /curevita-help/opportunities`
  GET    `GET /curevita-help/bytebio`
  GET    `GET /curevita-help/plans`
  POST   `POST /forms/bytebio-enquiry`

Sections: - Free career and research updates. - Academic/industry job
alerts. - Project positions and fellowships. - Walk-in interviews and
internships. - ByteBio promotional network for colleges, universities,
hospitals, diagnostic centres, coaching centres, and
research/skill-development institutes. - Why partner with
CurevitaHelp/ByteBio. - Starter Visibility Plan (quarterly), Growth &
Outreach Plan (half-yearly), Institutional & Healthcare Partner Plan
(annual).

The source draft lists plan amounts ₹4,000, ₹14,000, and ₹22,000. Treat
them as editable, dated commercial content and confirm before launch.

Tasks: 1. Create opportunity categories and searchable listings. 2. Add
expiry dates and automatic unpublishing for expired opportunities. 3.
Add newsletter subscription with double opt-in and unsubscribe. 4.
ByteBio enquiry fields: organization, contact person, official email,
phone, website, location, plan interest, campaign goals, brochure,
consent. 5. Admin can manage plan descriptions, prices, subscriptions,
and promotions.

### 6.11 Curevita Shop

  Item   Specification
  ------ --------------------------------
  GET    `GET /shop`
  GET    `GET /shop/books-journals`
  GET    `GET /shop/collections/{slug}`

Sections: - Organic, biotechnology, sustainable-living collections. -
Research and academic books. - Curevita-published books. - Curated
external marketplace products.

Tasks: 1. Start as a catalogue/curated-links page unless direct checkout
is separately approved. 2. Product fields: title, summary, category,
image, source/merchant, external URL, active status. 3. Clearly label
external marketplace links. 4. Add link validation and periodic link
checking. 5. If direct commerce is later required, separately design
cart, order, tax, inventory, refunds, payment provider, and consumer-law
workflows. Do not store card details.

### 6.12 Collaboration

  Item   Specification
  ------ -----------------------------------------
  GET    `GET /collaboration`
  GET    `GET /collaboration/institutions`
  GET    `GET /collaboration/hospitals`
  GET    `GET /collaboration/diagnostic-centres`
  POST   `POST /forms/collaboration-enquiry`

Sections: - Laboratory solutions. - Industrial visits. - Colleges and
universities. - Institutional publishing and special issues. - Co-hosted
conferences and FDPs. - NEP-aligned skill certification and
internships. - Brand visibility and promotions. - Hospitals and medical
colleges. - Clinical case reports, biostatistics, CME/webinars, hospital
branding. - Diagnostic centres/pathology labs. - Epidemiological
whitepapers, assay R&D, technician training, health camps. - MoU tiers:
Academic/Knowledge MoU, Event & Publishing Partner, Strategic R&D &
Branding Partner.

Form fields: - Organization type/name. - Contact person/designation. -
Official email/phone. - Website/location. - Collaboration area. -
Proposed activities and expected outcomes. - Preferred MoU tier
(optional). - Supporting proposal/document. - Consent.

Tasks: 1. Create collaboration enquiry workflow. 2. Assign submissions
to an authorized partnership manager. 3. Track discussions, meetings,
proposals, MoU review, signed status. 4. Store signed agreements in
restricted document storage. 5. Do not auto-generate legally binding
MoUs without legal review.

### 6.13 Earn with Curevita

  Item   Specification
  ------ ----------------------------------------
  GET    `GET /earn-with-curevita`
  GET    `GET /earn-with-curevita/{track_slug}`
  POST   `POST /forms/earn-program-application`

Tracks in the draft: - Faculty/senior academics: guest editor special
issues, co-branded edited books/textbooks, institutional partnership
coordinator, paid webinar/workshop host. - PhD/postdoctoral scholars:
peer-review/language editing, graphical abstract/scientific figure
design, thesis-to-monograph scout. - Undergraduate/postgraduate
students: student brand ambassador, campus mobilizer,
micro-content/research digest creator.

Tasks: 1. Show each track's responsibilities, eligibility, selection
process, compensation model, and terms only after approval. 2.
Application fields: applicant/contact details, academic affiliation,
qualifications, preferred track, CV/portfolio, experience, referral
details, declaration. 3. Add internal review and acceptance workflow. 4.
Keep commission/royalty figures as configurable approved policy content;
never promise earnings as guaranteed. 5. Do not publish personal
WhatsApp numbers unless the organization confirms the number and its
intended public use.

### 6.14 Testimonials

  Item   Specification
  ------ ---------------------
  GET    `GET /testimonials`

Sections: - Academic and book publishing. - Conferences and award
ceremonies. - Skill development, webinars, and institutional
partnerships. - Approved short promotional quotes.

Tasks: 1. Store quote, attribution, designation, organization, photo,
consent evidence, display order, and publication status. 2. Obtain
written permission before publishing identifiable testimonials. 3. Add
admin approval and unpublish controls. 4. Do not fabricate, rewrite into
stronger claims, or publish placeholder names as real testimonials.

### 6.15 Technology Business Incubator

  Item   Specification
  ------ --------------------------------------------
  GET    `GET /technology-business-incubator`
  GET    `GET /incubator/verticals/{vertical_slug}`
  GET    `GET /apply/incubator`
  POST   `POST /forms/incubator-application`

Sections: - CBAT-TBI executive vision and value proposition. - Six
incubation verticals: 1. Biotechnology. 2. Pharmacy and Drug Discovery.
3. Laboratory Technology. 4. Health and Medical Science. 5. Agriculture
Science. 6. Venture Administration and Governance. - Shared technical
facilities. - Curevita BioData & AI Compute Hub. - Diagnostic
Prototyping & QA Cell. - Three-pillar venture support model. -
Pre-incubation / Ignite (3 months). - Core incubation / Build & Validate
(12--18 months). - Scale-up / Scale (6--12 months). - KPIs and
governance.

Application fields: - Founder/contact details. - Startup/project name. -
Stage and incorporation status. - Vertical and problem statement. -
Proposed solution and innovation. - Scientific/technical validation
status. - Team details. - IP/patent status. - Funding needs and
milestones. - Pitch deck/business plan upload. - Consent and
declaration.

Tasks: 1. Add application submission and document storage. 2. Review by
authorized scientific/incubation committee. 3. Track stages, mentor
assignments, review notes, and decisions. 4. Restrict confidential
business/IP documents. 5. Add a disclaimer that submission does not
guarantee admission, funding, lab access, or regulatory approval.

### 6.16 Free Facilities

  Item   Specification
  ------ ---------------------------------------
  GET    `GET /free-facilities`
  GET    `GET /free-facilities/newsletter`
  POST   `POST /forms/newsletter-subscription`

Sections: - Free event participation. - Free news and updates. -
Mentorship and guidance. - Open-access reading and manuscript submission
links. - Explain that publication/DOI/processing fees may still apply
where relevant. - Health assessment concept marked as a later-phase
feature.

Tasks: 1. Build a newsletter subscription with double opt-in,
unsubscribe token, and consent timestamp. 2. Add open-access links only
after confirming their destination. 3. Add a mentorship enquiry CTA if a
managed intake workflow is approved. 4. Do not imply that every
publication service is free.

### 6.17 Contact Us

  Item   Specification
  ------ -----------------------
  GET    `GET /contact`
  POST   `POST /forms/contact`

Fields: - Name. - Email. - Phone (optional). - Subject/category. -
Message. - Consent. - Honeypot field for basic bot detection.

Tasks: 1. Store contact enquiries. 2. Send acknowledgement and internal
notification. 3. Rate-limit by IP and normalized email. 4. Show a
reference number and generic success message. 5. Do not echo submitted
HTML or unsafe user input into the response.

### 6.18 Legal and utility pages

  Page                      Route
  ------------------------- -----------------------------
  Privacy Policy            `GET /privacy-policy`
  Terms and Conditions      `GET /terms-and-conditions`
  Cookie/Tracking Notice    `GET /cookie-policy`
  Accessibility Statement   `GET /accessibility`
  Sitemap                   `GET /sitemap.xml`
  Robots                    `GET /robots.txt`
  Health                    `GET /healthz`
  Readiness                 `GET /readyz`

Legal pages require organization/legal approval. Include privacy
disclosures for enquiry records, uploaded documents, newsletter
subscriptions, analytics, cookies, and retention.

------------------------------------------------------------------------

## 7. Form security and submission standard

**Every state-changing browser form must use a secure POST flow.** Do
not use GET for creating, updating, deleting, registering, or uploading
records.

### 7.1 Standard form requirements

For every form: 1. Render a CSRF token bound to the user's session. 2.
Submit using POST over HTTPS. 3. Validate all fields server-side with
Pydantic and domain-level rules. 4. Normalize and validate email, phone,
URL, date, enum, and identifier fields. 5. Enforce maximum request body
size and per-field length. 6. Escape user content when rendering; never
mark user input as trusted HTML. 7. Use parameterized ORM queries; never
concatenate user input into SQL. 8. Apply per-IP and per-identity rate
limits. 9. Use a honeypot and/or managed CAPTCHA only when risk
justifies it. 10. Use Post/Redirect/Get after successful HTML form
submissions. 11. Use generic user-facing errors; log technical details
securely. 12. Generate a random, non-sequential submission reference.
13. Record consent text/version, timestamp, and source context when
consent is required. 14. Add idempotency protection for sensitive or
payment-adjacent submissions. 15. Notify users only after the database
transaction commits.

### 7.2 CSRF and session security

-   Use a maintained session middleware with a strong random secret from
    the environment/secret manager.
-   Set cookies `Secure`, `HttpOnly`, and an appropriate `SameSite`
    policy.
-   Rotate session identifiers after authentication and privilege
    changes.
-   Validate CSRF token on all unsafe methods (POST/PUT/PATCH/DELETE).
-   Protect login, logout, password reset, admin actions, and upload
    forms.
-   Do not put CSRF tokens in URLs.
-   For AJAX POST requests, send the CSRF token in a custom header and
    validate it server-side.

### 7.3 Authentication and authorization

-   Use Argon2id password hashes.
-   Generic login/reset messages to prevent account enumeration.
-   Login rate limiting and progressive delay.
-   Email verification for new accounts if public accounts are enabled.
-   Password reset tokens must be random, single-use, short-lived, and
    stored hashed.
-   Role-based access control: `super_admin`, `content_admin`,
    `reviewer`, `partnership_manager`, `event_manager`, `support_agent`.
-   Enforce authorization in backend dependencies/services, not by
    hiding buttons.
-   Require MFA for administrator accounts.
-   Log privileged actions and changes to sensitive submissions.

### 7.4 File upload security

-   Allow only explicit extensions per form.
-   Check file signature/magic bytes; do not trust extension or browser
    MIME type.
-   Set file size and file-count limits.
-   Generate storage names; never use the supplied filename as a path.
-   Store outside the web root or in private object storage.
-   Scan with antivirus/malware tooling before staff download.
-   Reject executable and archive formats unless there is a specific
    reviewed requirement.
-   Prevent path traversal, double extensions, and decompression bombs.
-   Serve downloads through an authorization-checked endpoint with safe
    `Content-Disposition`.
-   Keep upload metadata and audit trail in the database.

### 7.5 Email and notification security

-   Use a transactional email provider/SMTP relay with credentials in
    secrets.
-   Use verified sender domains and SPF/DKIM/DMARC.
-   Avoid placing private submission details or uploaded documents in
    email.
-   Use email links with short-lived signed tokens for verification.
-   Queue email jobs with retry and dead-letter handling.
-   Make notifications idempotent to avoid duplicate messages.

### 7.6 Payment security (only if enabled)

-   Use a PCI-compliant payment gateway hosted checkout.
-   Amount, currency, product, and order reference must be calculated
    server-side.
-   Verify webhook signatures and event IDs.
-   Verify final payment status with the provider.
-   Make webhook processing idempotent.
-   Never store card number, CVV, or raw payment credentials.
-   Do not accept a browser redirect as proof of payment.
-   Store gateway transaction references and reconciliation state only.
-   Payment page and fee policy require separate approval before
    implementation.

### 7.7 Browser security headers

Configure and test: - Content-Security-Policy (start with report-only,
then enforce). - Strict-Transport-Security after HTTPS is fully
configured. - X-Content-Type-Options: `nosniff`. - Referrer-Policy. -
Permissions-Policy. - Frame protection using CSP `frame-ancestors`. -
Secure cookie flags.

------------------------------------------------------------------------

## 8. Data model backlog

Create SQLAlchemy models and Alembic migrations for the following
entities. Use UUIDs or other non-guessable public identifiers where
appropriate; keep internal primary keys separate from public references.

  -----------------------------------------------------------------------
  Entity                              Main fields / purpose
  ----------------------------------- -----------------------------------
  User                                id, email, password_hash,
                                      is_active, is_verified, created_at,
                                      last_login_at

  Role / UserRole                     role definitions and user-role
                                      assignments

  AuditLog                            actor, action, entity type/id,
                                      timestamp, request metadata, safe
                                      change summary

  PageContent                         slug, title, body/structured
                                      blocks, SEO fields, status,
                                      published_at

  LeadershipProfile                   name, designation, biography,
                                      image, group, display order,
                                      approval

  Service                             title, category, description,
                                      active flag, display order

  Journal                             title, slug, acronym, scope,
                                      policies, external URLs, status

  Book                                title, authors, description, cover,
                                      ISBN/DOI, store URLs, status

  Event                               title, slug, description, dates,
                                      venue/mode, capacity, fee, status

  EventRegistration                   event, participant details,
                                      reference, status, submitted_at

  AwardCampaign                       title, slug, categories, tracks,
                                      deadline, fee policy, status

  AwardNomination                     campaign, nominee/nominator,
                                      category, evidence, status,
                                      reference

  Enquiry                             type, contact details,
                                      message/details, status,
                                      assigned_to, reference

  Application                         program type, applicant details,
                                      structured answers, status,
                                      reference

  PublicationEnquiry                  applicant, requested services,
                                      manuscript metadata, timeline,
                                      status

  PartnershipEnquiry                  organization, collaboration track,
                                      proposal, MoU tier, status

  NewsItem                            title, slug, category, body, source
                                      URL, publish/expiry dates, status

  NewsSubmission                      submitter/institution, category,
                                      notice data, attachment, moderation
                                      status

  Opportunity                         title, type, location/mode,
                                      deadline, source, status

  NewsletterSubscriber                email, consent state, verification
                                      token hash, unsubscribe token hash

  Testimonial                         quote, attribution, consent
                                      evidence, status

  ProductLink                         title, category, external URL,
                                      merchant, status

  IncubatorApplication                startup/project details, vertical,
                                      stage, confidential attachments,
                                      status

  Upload                              owner entity, storage key, original
                                      display name, detected type, size,
                                      scan state

  Notification                        recipient, type, template, delivery
                                      state, retry metadata

  PaymentRecord (optional)            reference, gateway,
                                      amount/currency, verified status,
                                      provider transaction ID
  -----------------------------------------------------------------------

Data design requirements: - Add `created_at`, `updated_at`, and
appropriate actor IDs. - Use UTC timestamps in the database; render
local timezone for the user. - Add indexes for slug, status, email,
created date, and foreign keys used in admin filters. - Use soft-delete
only where there is a real recovery/audit requirement; otherwise define
retention and deletion behavior. - Avoid collecting sensitive personal
or health information unless necessary and approved. - Define retention
periods for enquiries, applications, documents, and newsletter records
before production.

------------------------------------------------------------------------

## 9. Admin portal

Admin routes must be protected by authentication, role checks, MFA
policy, CSRF, and audit logging.

  ----------------------------------------------------------------------------------
  Route                                          Purpose
  ---------------------------------------------- -----------------------------------
  `GET /admin/login`                             Admin login

  `POST /admin/login`                            Authenticate

  `POST /admin/logout`                           Logout

  `GET /admin`                                   Dashboard

  `GET /admin/enquiries`                         Search/filter enquiries

  `GET /admin/enquiries/{id}`                    Enquiry detail

  `POST /admin/enquiries/{id}/status`            Update status/assignment

  `GET /admin/applications`                      Application queue

  `GET /admin/applications/{id}`                 Application detail

  `POST /admin/applications/{id}/status`         Review decision

  `GET /admin/submissions/news`                  News moderation queue

  `POST /admin/submissions/news/{id}/moderate`   Approve/reject/request changes

  `GET /admin/events`                            Event management

  `POST /admin/events`                           Create event

  `POST /admin/events/{id}`                      Update event

  `GET /admin/content`                           CMS content listing

  `POST /admin/content/{id}`                     Update content

  `GET /admin/users`                             User/role administration

  `GET /admin/audit-logs`                        Audit log search
  ----------------------------------------------------------------------------------

Admin tasks: 1. Dashboard counters for new enquiries, pending
applications, upcoming events, moderation queue. 2. Search, filters,
sorting, pagination, and CSV export with permission checks. 3. Detail
view with private file download controls. 4. Status transition
validation. 5. Internal notes separate from user-visible comments. 6.
Assignment to responsible staff. 7. Email communication history and
delivery state. 8. Content preview and publish/unpublish workflow. 9.
Audit records for every sensitive action. 10. No public admin
registration. Provision the first admin through a secure CLI/bootstrap
procedure.

------------------------------------------------------------------------

## 10. Route registry summary

This is the proposed route map for implementation. Form endpoints are
POST-only and should redirect to a success page or the originating page
with a safe flash message.

``` text
PUBLIC PAGES
GET  /                                  Home
GET  /about                             About Us
GET  /research-development              Research & Development
GET  /laboratory-solutions              Laboratory Solutions
GET  /internships-certifications        Internships & Certifications
GET  /writing-publication               Writing & Publication
GET  /books-journals                    Books & Journals
GET  /books                             Book catalogue
GET  /journals                          Journal portfolio
GET  /journals/{journal_slug}           Journal detail
GET  /conferences-events                Conferences & Events
GET  /events                            Event listing
GET  /events/{event_slug}               Event detail
GET  /awards                            Awards
GET  /awards/{award_slug}               Award detail
GET  /news                              News listing
GET  /news/{news_slug}                  News detail
GET  /notifications                     Notifications
GET  /curevita-help                     CurevitaHelp
GET  /curevita-help/opportunities       Opportunities
GET  /curevita-help/bytebio             ByteBio
GET  /curevita-help/plans               Outreach plans
GET  /shop                              Curevita Shop
GET  /shop/books-journals               Shop books/journals
GET  /shop/collections/{slug}           Product collection
GET  /collaboration                     Collaboration
GET  /collaboration/institutions        Institutional collaboration
GET  /collaboration/hospitals           Hospital collaboration
GET  /collaboration/diagnostic-centres  Diagnostic-centre collaboration
GET  /earn-with-curevita                Earn with Curevita
GET  /earn-with-curevita/{track_slug}   Track detail
GET  /testimonials                      Testimonials
GET  /technology-business-incubator     Technology Business Incubator
GET  /incubator/verticals/{slug}        Incubation vertical detail
GET  /free-facilities                   Free Facilities
GET  /contact                           Contact
GET  /privacy-policy                    Privacy Policy
GET  /terms-and-conditions              Terms
GET  /cookie-policy                     Cookie Policy
GET  /accessibility                     Accessibility

FORM PAGES
GET  /apply/internship                  Internship application
GET  /apply/writing-enquiry             Writing enquiry
GET  /apply/book-publication             Book publication registration
GET  /apply/event                       Event registration
GET  /apply/award-nomination             Award nomination
GET  /submit-news                       News/institution submission
GET  /apply/collaboration                Collaboration enquiry
GET  /apply/earn-program                 Earn programme application
GET  /apply/incubator                    Incubator application

FORM POSTS
POST /forms/contact
POST /forms/laboratory-enquiry
POST /forms/internship-application
POST /forms/writing-enquiry
POST /forms/book-publication
POST /forms/event-registration
POST /forms/award-nomination
POST /forms/news-submission
POST /forms/bytebio-enquiry
POST /forms/collaboration-enquiry
POST /forms/earn-program-application
POST /forms/incubator-application
POST /forms/newsletter-subscription

AUTH / SYSTEM
GET  /auth/login
POST /auth/login
POST /auth/logout
GET  /auth/forgot-password
POST /auth/forgot-password
GET  /auth/reset-password
POST /auth/reset-password
GET  /healthz
GET  /readyz
GET  /sitemap.xml
GET  /robots.txt
```

Do not create a separate public user account system unless the
organization needs application tracking, saved drafts, or subscriber
preferences. If accounts are required, add registration, email
verification, profile, and account deletion workflows with their own
threat model.

------------------------------------------------------------------------

## 11. SEO, accessibility, and content quality

### SEO tasks

-   Unique title and meta description per page.
-   Canonical URL for each indexable page.
-   Open Graph metadata and social preview image.
-   XML sitemap with published pages only.
-   Robots rules for admin, authentication, and private pages.
-   Structured data only where the page content qualifies and data is
    accurate.
-   Human-readable slugs.
-   Redirect map for any existing URLs being replaced.
-   Descriptive alt text for meaningful images; empty alt for decorative
    images.
-   Avoid keyword stuffing and unsupported claims.

### Accessibility tasks

-   Semantic landmarks and heading hierarchy.
-   Keyboard-operable navigation and controls.
-   Visible focus states.
-   Labels and descriptions for every form field.
-   Error summary and inline field errors.
-   Announce asynchronous status changes using ARIA live regions.
-   Accessible tables and dialogs.
-   Color contrast and reduced motion.
-   Test with keyboard-only navigation and screen reader spot checks.

### Content governance tasks

-   Establish one approved source of truth for fees, deadlines,
    eligibility, journal policies, accreditation/indexing claims,
    contact details, and external links.
-   Make time-sensitive campaigns expire automatically.
-   Keep draft, review, approved, published, archived states.
-   Record who approved content and when.
-   Never publish placeholder testimonials, fabricated partnerships,
    unverified indexing claims, or unsupported accreditation statements.

------------------------------------------------------------------------

## 12. Testing strategy and acceptance criteria

### Unit tests

-   Pydantic validation and normalization.
-   Service business rules and status transitions.
-   Permission policy functions.
-   Reference number generation.
-   File validation.
-   Fee/currency calculations if payment is approved.

### Integration tests

-   Each GET route renders the expected template.
-   Every form POST rejects missing/invalid CSRF.
-   Every form POST validates fields server-side.
-   Valid form submission persists one record and returns a reference.
-   Duplicate/idempotent requests do not create duplicate records.
-   Email failure does not roll back a committed submission; it creates
    a retryable notification.
-   Unauthorized users cannot access admin pages or private files.
-   Database migrations apply cleanly to an empty database and upgrade
    from the previous release.

### Security tests

-   SQL injection payloads.
-   Stored/reflected XSS payloads.
-   CSRF.
-   IDOR on application/enquiry/file IDs.
-   Authentication brute force and account enumeration.
-   Session fixation and cookie flags.
-   Path traversal and malicious file uploads.
-   SSRF through submitted URLs (if server fetches URLs; preferably do
    not fetch user URLs).
-   Mass assignment and over-posting.
-   Rate-limit bypass.
-   Authorization bypass through direct POST.
-   Dependency vulnerability scan.

### End-to-end tests

-   Visitor browses from home to each service page.
-   Visitor submits each form successfully and sees a reference.
-   Invalid forms show accessible errors without losing valid inputs.
-   Admin signs in with MFA and reviews a submission.
-   Admin approves a news submission and it appears publicly.
-   Admin publishes an event and visitor registers.
-   Newsletter double opt-in and unsubscribe work.
-   Mobile navigation and forms work at common viewport widths.

### Definition of done for every page

-   Route exists and is registered in the correct router.
-   Template extends `base.html`.
-   Shared CSS is used; page CSS is scoped and responsive.
-   Page has title, description, canonical URL, and proper heading
    hierarchy.
-   All links resolve to valid internal routes or approved external
    URLs.
-   All forms use secure POST and server-side validation.
-   Authorization and CSRF tests pass for state-changing actions.
-   Loading, empty, success, and error states are implemented.
-   Content owner has approved all claims, prices, deadlines, and links.
-   Automated tests pass and the page is reviewed on desktop and mobile.

------------------------------------------------------------------------

## 13. Task-by-task implementation plan

Use these phases as a delivery backlog. Complete each task in order; do
not start payment or health-data processing before their separate
approvals.

### Phase 0 --- Discovery and content approval

-   [ ] Confirm organization legal name, public brand name, logo, brand
    colors, fonts, official addresses, email addresses, phone numbers,
    and social links.
-   [ ] Confirm which items are public pages versus links to external
    portals.
-   [ ] Confirm whether ERP login is external and obtain its approved
    destination.
-   [ ] Confirm fees, packages, deadlines, currencies, refund terms, and
    effective dates.
-   [ ] Verify all journal names, journal scopes, indexing statements,
    and submission destinations.
-   [ ] Verify all partnership/MoU/accreditation claims and supporting
    evidence.
-   [ ] Approve leadership biographies and profile photographs.
-   [ ] Obtain written consent for testimonials and author spotlights.
-   [ ] Approve privacy policy, terms, retention, consent wording, and
    cookie/analytics policy.
-   [ ] Decide whether public user accounts are needed.
-   [ ] Decide whether online payment is in scope for the first release.
-   [ ] Decide who owns content moderation and each enquiry/application
    queue.

**Deliverable:** Approved sitemap, content register, form register, fee
register, external-link register, and acceptance sign-off.

### Phase 1 --- Repository and application foundation

-   [ ] Create Git repository and branch protection.
-   [ ] Create Python project and dependency lock.
-   [ ] Configure FastAPI application factory and router registration.
-   [ ] Configure environment settings and `.env.example`.
-   [ ] Configure PostgreSQL connection and SQLAlchemy session
    lifecycle.
-   [ ] Configure Alembic migrations.
-   [ ] Add structured logging and request correlation IDs.
-   [ ] Add exception handlers and safe error pages.
-   [ ] Add health and readiness endpoints.
-   [ ] Add formatting, linting, type checking, and test commands.
-   [ ] Add development/staging/production configuration separation.

**Deliverable:** Bootable application with database connection,
migrations, tests.

### Phase 2 --- Shared UI system

-   [ ] Build `base.html`.
-   [ ] Build `_header.html`, `_primary_nav.html`,
    `_secondary_nav.html`, and `_footer.html`.
-   [ ] Build flash-message, breadcrumb, pagination, and form-error
    components.
-   [ ] Build `base.css` design tokens and global styles.
-   [ ] Build common responsive navigation and mobile menu.
-   [ ] Build `base.js`, `navigation.js`, and `forms.js`.
-   [ ] Add reusable card, button, badge, table, alert, and form
    components.
-   [ ] Add accessibility skip link, focus states, and keyboard
    behavior.
-   [ ] Add favicon, logo assets, and image optimization conventions.
-   [ ] Verify shared layout at mobile, tablet, and desktop breakpoints.

**Deliverable:** Stable shared shell inherited by all public pages.

### Phase 3 --- Public informational pages

-   [ ] Home.
-   [ ] About Us.
-   [ ] R&D and Laboratory Solutions.
-   [ ] Internships and Certifications.
-   [ ] Writing and Publication.
-   [ ] Books and Journals.
-   [ ] Conferences and Events.
-   [ ] Awards.
-   [ ] News and Notifications.
-   [ ] CurevitaHelp and ByteBio.
-   [ ] Curevita Shop catalogue.
-   [ ] Collaboration.
-   [ ] Earn with Curevita.
-   [ ] Testimonials.
-   [ ] Technology Business Incubator.
-   [ ] Free Facilities.
-   [ ] Contact.
-   [ ] Privacy, Terms, Cookie Policy, Accessibility.

For each page: - \[ \] Add route, template, page metadata, content
blocks, and page stylesheet if needed. - \[ \] Add breadcrumbs and
navigation active state. - \[ \] Add approved images and alt text. - \[
\] Add CTA links to the correct forms. - \[ \] Add responsive and
accessibility tests.

**Deliverable:** All public pages navigable with approved content.

### Phase 4 --- Database and secure form foundation

-   [ ] Implement User, Role, AuditLog, Upload, Enquiry, Application,
    Notification models.
-   [ ] Add migrations and database indexes.
-   [ ] Implement CSRF/session handling.
-   [ ] Implement reusable Pydantic form schemas.
-   [ ] Implement form service/repository pattern.
-   [ ] Implement public reference number generation.
-   [ ] Implement rate limiting and honeypot.
-   [ ] Implement secure upload pipeline.
-   [ ] Implement email templates and notification queue.
-   [ ] Implement Post/Redirect/Get and flash messages.
-   [ ] Add tests for CSRF, validation, duplicate requests, and private
    files.

**Deliverable:** Reusable secure submission framework used by all forms.

### Phase 5 --- Forms and workflows

-   [ ] Contact form.
-   [ ] Laboratory enquiry form.
-   [ ] Internship application form.
-   [ ] Writing and publication enquiry form.
-   [ ] Book publication registration form.
-   [ ] Event registration form.
-   [ ] Award nomination form.
-   [ ] News/institution/advertisement submission form.
-   [ ] ByteBio enquiry form.
-   [ ] Collaboration enquiry form.
-   [ ] Earn with Curevita application form.
-   [ ] Incubator application form.
-   [ ] Newsletter double opt-in and unsubscribe.
-   [ ] Add acknowledgement email and staff notification for each
    workflow.
-   [ ] Add admin status transitions and assignment rules.
-   [ ] Add end-to-end tests for each form.

**Deliverable:** All agreed public forms securely create manageable
records.

### Phase 6 --- Admin portal and CMS

-   [ ] Implement admin login/logout and MFA.
-   [ ] Implement role/permission dependencies.
-   [ ] Implement admin dashboard.
-   [ ] Implement enquiry list/detail/status/assignment.
-   [ ] Implement application list/detail/review.
-   [ ] Implement news moderation.
-   [ ] Implement event management.
-   [ ] Implement page content management.
-   [ ] Implement journals/books/products management.
-   [ ] Implement testimonials and leadership profile management.
-   [ ] Implement audit log viewer.
-   [ ] Add safe CSV exports.
-   [ ] Add admin authorization and IDOR tests.

**Deliverable:** Staff can securely manage content and incoming
submissions.

### Phase 7 --- SEO, accessibility, and performance

-   [ ] Add page-specific metadata and canonical links.
-   [ ] Add sitemap and robots.
-   [ ] Add Open Graph previews.
-   [ ] Optimize images and static asset caching.
-   [ ] Add lazy loading for below-the-fold images.
-   [ ] Add pagination for long listings.
-   [ ] Add database indexes based on query plans.
-   [ ] Add accessibility checks and keyboard walkthrough.
-   [ ] Add performance budget and Lighthouse review.
-   [ ] Configure CDN/static asset strategy if needed.

**Deliverable:** Search-friendly, accessible, performant website.

### Phase 8 --- Security, release, and operations

-   [ ] Complete threat model and data-flow review.
-   [ ] Complete security test suite.
-   [ ] Run dependency and container scans.
-   [ ] Configure production secrets and key rotation process.
-   [ ] Configure HTTPS, security headers, and secure cookies.
-   [ ] Configure database backups and test restore.
-   [ ] Configure log aggregation and error monitoring.
-   [ ] Configure email deliverability.
-   [ ] Configure uptime/readiness monitoring.
-   [ ] Deploy to staging and run smoke tests.
-   [ ] Obtain content/legal sign-off.
-   [ ] Deploy production with rollback plan.
-   [ ] Document operational runbooks and admin guide.

**Deliverable:** Production deployment with monitoring, backup,
rollback, and support ownership.

### Phase 9 --- Later enhancements (not required for first launch)

-   [ ] Health assessment landing page and privacy review.
-   [ ] Module 01: BMI, BMR/TDEE, WHR, and body-fat educational
    calculators.
-   [ ] Module 02: wellbeing self-check.
-   [ ] Module 03: lifestyle audit.
-   [ ] Module 04: combined printable health report.
-   [ ] Clinical/medical expert review of formulas, scoring, wording,
    and risk guidance.
-   [ ] Privacy impact assessment before storing any health-related
    responses.
-   [ ] Prefer local browser calculations and avoid saving health inputs
    by default.
-   [ ] Add payment gateway only after business, legal, tax, refund, and
    provider requirements are approved.
-   [ ] Add member portal/application tracking if required.
-   [ ] Add direct shop checkout only with a separate commerce design.

------------------------------------------------------------------------

## 14. Release milestones

  -----------------------------------------------------------------------
  Milestone               Scope                   Exit condition
  ----------------------- ----------------------- -----------------------
  M0 --- Approved         Content, navigation,    Owners approve sitemap
  specification           forms, policy decisions and source-of-truth
                                                  registers

  M1 --- Foundation       FastAPI, DB,            App boots and is
                          migrations,  green

  M2 --- Shared frontend  `base.html`,            Responsive shared shell
                          `base.css`, common      approved
                          components              

  M3 --- Public website   All informational pages All pages navigable and
                                                  content approved

  M4 --- Secure           Form framework and      Form/security test
  submissions             public forms            suite passes

  M5 --- Admin operations Admin dashboard,        Authorized staff can
                          moderation, CMS         manage submissions

  M6 --- Production       SEO, accessibility,     Staging acceptance and
  readiness               monitoring, backup,     release sign-off
                          security                

  M7 --- Later features   Health assessment,      Separate requirements
                          payments, member        and approvals complete
                          portal, commerce        
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 15. Key implementation decisions and cautions

1.  **Server-rendered first:** Use Jinja2 for public pages and forms.
    This provides simple routing, SEO, and predictable server-side
    security. Add JavaScript/jQuery for interaction, not as a
    replacement for server validation.
2.  **Modular monolith:** Keep modules separated by router/service/model
    boundaries. Do not introduce microservices until scale or team
    ownership justifies them.
3.  **Database-backed content:** Events, news, journals, books,
    leadership, testimonials, plans, and opportunities should be
    editable through controlled admin workflows.
4.  **No public file paths:** Uploaded application files must never be
    stored in `static/`.
5.  **No trust in client data:** Recalculate fees, check capacity,
    validate status transitions, and enforce permissions on the server.
6.  **External platforms:** ERP, journal submission, Amazon/marketplace,
    and external forms should be links/integrations, not silently
    replicated systems.
7.  **Claims and fees:** The supplied PDF is the content source for this
    draft, but claims, fees, deadlines, indexing status, and external
    URLs need owner verification before publication.
8.  **Health features:** The PDF labels the assessment as a later
    implementation. Keep it out of the initial release and subject it to
    medical/privacy review.
9.  **Payments:** A fee display does not imply payment collection is
    approved. Build payment only after a separate gateway and
    reconciliation specification.
10. **Privacy by design:** Collect the minimum data necessary, define
    retention, restrict access, and provide a clear privacy notice.

------------------------------------------------------------------------

## 16. First implementation sprint

Recommended first sprint tasks:

1.  Create repository, FastAPI app, settings, database, and Alembic.
2.  Create `base.html`, shared components, `base.css`, and navigation
    JavaScript.
3.  Implement Home, About, and Contact pages.
4.  Implement the reusable CSRF-protected contact form and email
    notification.
5.  Add unit/integration tests, and staging
    deployment.
6.  Review the shared design and route conventions before building the
    remaining pages.

**Sprint acceptance:** The application starts locally from documented
instructions, renders the shared layout on desktop/mobile, serves
Home/About/Contact, accepts a valid secure contact submission, rejects
invalid/CSRF-less submissions, persists the enquiry, and passes.

------------------------------------------------------------------------

## 17. Project-level definition of done

The website is ready for production only when:

-   Every approved page in the sitemap is implemented.
-   Every visible CTA leads to a valid page, form, or approved external
    destination.
-   All forms use secure POST and authoritative server-side validation.
-   Admin routes and private files are authorization-protected.
-   Content owners have approved all public claims, fees, deadlines,
    contacts, and links.
-   Privacy, terms, retention, and consent requirements are approved.
-   Automated tests and security checks pass.
-   Staging smoke tests pass on desktop and mobile.
-   HTTPS, security headers, backups, monitoring, alerting, and rollback
    are operational.
-   Staff have an admin guide and know how to handle enquiries and
    applications.
