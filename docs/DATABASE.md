# Database Design Specification – Curevita Research

**Database Engine:** **SQLite 3** (3.35+ with FTS5) — Local **and** Production
**ORM / Migrations:** SQLAlchemy 2.x · Alembic (`render_as_batch=True`)
**Document Version:** v2.0 (Phase 0 Baseline)
**Last Updated:** 2026-12-23

> **Scope Alignment:** No PostgreSQL, no Redis, no gateway payment tables (`transactions`, `refunds`), and no internal journal manuscript/article tables (`issues`, `articles`, `editorial_members`, `manuscripts`, `reviews`).

---

## 1. SQLite Configuration & Conventions

### 1.1 File Location & Permissions
| Environment | Path | Permissions |
|---|---|---|
| Development | `./db/curevita.db` *(gitignored)* | Default user permissions |
| Production | `/var/lib/curevita/db/curevita.db` *(outside web root)* | Owner `curevita:curevita`, file `0600`, dir `0700` |

### 1.2 Connection Pragmas
Executed on every SQLAlchemy SQLite connection (`connect` event in `app/core/database.py`):

```sql
PRAGMA journal_mode = WAL;      -- Concurrent reads during writes
PRAGMA foreign_keys = ON;       -- Enforce FK constraints
PRAGMA busy_timeout = 5000;     -- Wait up to 5000 ms before SQLITE_BUSY
PRAGMA synchronous = NORMAL;    -- Recommended durability/speed balance with WAL
PRAGMA temp_store = MEMORY;     -- Faster sorting and FTS5 operations
```

SQLAlchemy engine uses `connect_args={"check_same_thread": False}` for FastAPI threadpool compatibility.

### 1.3 Naming & Column Conventions
- **Tables:** lowercase `snake_case`, plural nouns (`users`, `lab_enquiries`, `payment_records`).
- **Primary keys:** `id INTEGER PRIMARY KEY` (SQLAlchemy `Integer`). Public-facing references use unique `reference_no` (`CRN-<MOD>-<YYYY>-<NNNNN>`), `certificate_no` (`CRN-CERT-<YYYY>-<NNNNNN>`), or `uuid` where enumeration should be prevented.
- **Timestamps:** `created_at` and `updated_at` stored as UTC ISO-8601 `DATETIME` strings (`YYYY-MM-DD HH:MM:SS` UTC).
- **Soft delete:** `deleted_at DATETIME NULL` on business records requiring audit history. Active queries filter `WHERE deleted_at IS NULL`.
- **Booleans:** SQLite `INTEGER` (`0`/`1`) enforced via `CHECK (col IN (0, 1))`.
- **Enums:** SQLite `TEXT` with `CHECK (col IN (...))` constraints (easily altered via Alembic batch mode).
- **JSON:** SQLAlchemy `JSON` stored as `TEXT` (valid JSON object/array), used for dynamic form answers and structured metadata.
- **Money:** Stored as integer minor units or `NUMERIC(12, 2)` paired with ISO currency `TEXT` (default `'INR'`). Never `FLOAT`.
- **Migrations:** Alembic configured with `render_as_batch=True` so SQLite table rebuilds handle `ALTER TABLE` safely. Always back up the `.db` file before running `alembic upgrade head` in production.

---

## 2. Core Entity-Relationship Diagram

```mermaid
erDiagram
    USERS ||--o{ USER_ROLES : has
    ROLES ||--o{ USER_ROLES : grants
    ROLES ||--o{ ROLE_PERMISSIONS : has
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : defines
    USERS ||--o{ SESSIONS : holds
    USERS ||--o{ APPLICATIONS : submits
    USERS ||--o{ PAYMENT_RECORDS : owes
    USERS ||--o{ FILES : uploads
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o{ SUPPORT_TICKETS : opens

    APPLICATION_FORMS ||--o{ FORM_FIELDS : defines
    APPLICATION_FORMS ||--o{ APPLICATIONS : instantiates
    APPLICATIONS ||--o{ APPLICATION_DOCUMENTS : attaches
    APPLICATIONS ||--o{ APPLICATION_STATUS_HISTORY : tracks
    FILES ||--o{ APPLICATION_DOCUMENTS : backs

    PROGRAMS ||--o{ BATCHES : schedules
    BATCHES ||--o{ ENROLLMENTS : enrolls
    ENROLLMENTS ||--o| CERTIFICATES : earns

    EVENTS ||--o{ EVENT_SESSIONS : schedules
    EVENTS ||--o{ EVENT_REGISTRATIONS : registers
    EVENTS ||--o{ EVENT_SUBMISSIONS : receives
    EVENTS ||--o{ GALLERY_ITEMS : showcases

    AWARDS ||--o{ AWARD_CATEGORIES : groups
    AWARD_CATEGORIES ||--o{ NOMINATIONS : receives
    NOMINATIONS ||--o| AWARD_WINNERS : wins

    AUTHORS }o--o{ BOOKS : writes
    STARTUPS ||--o{ FOUNDERS : has
    STARTUPS ||--o{ INCUBATOR_PROJECTS : runs
    INCUBATOR_PROJECTS ||--o{ MILESTONES : tracks
    MENTORS }o--o{ INCUBATOR_PROJECTS : advises

    AFFILIATES ||--o{ REFERRAL_CODES : owns
    AFFILIATES ||--o{ REFERRALS : tracks
    REFERRALS ||--o| COMMISSIONS : earns
    AFFILIATES ||--o{ PAYOUT_REQUESTS : requests
```

---

## 3. Schema Specification by Domain

Common columns omitted from per-table summaries where noted: **`id`** (`INTEGER PK`), **`created_at`** (`DATETIME NOT NULL`), **`updated_at`** (`DATETIME NOT NULL`), and **`deleted_at`** (`DATETIME NULL` on soft-deletable tables labeled `[SD]`).

### 3.1 Identity, Access & Sessions

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `users` `[SD]` | `full_name` TEXT, `email` TEXT, `mobile` TEXT, `password_hash` TEXT, `country` TEXT, `organization` TEXT, `designation` TEXT, `department` TEXT, `orcid` TEXT, `qualification` TEXT, `bio` TEXT, `photo_file_id` INT FK(`files`), `email_verified` INT(0), `is_active` INT(1), `failed_login_count` INT(0), `locked_until` DATETIME, `last_login_at` DATETIME | `UNIQUE(email)` (case-insensitive `COLLATE NOCASE`), `IDX(is_active)` |
| `roles` | `name` TEXT (`super_admin`,`admin`,`editor`,`reviewer`,`user`), `description` TEXT | `UNIQUE(name)` |
| `permissions` | `code` TEXT (e.g. `nominations.approve`), `description` TEXT | `UNIQUE(code)` |
| `user_roles` | `user_id` FK(`users`), `role_id` FK(`roles`), `assigned_by` FK(`users`) | `PK(user_id, role_id)` |
| `role_permissions` | `role_id` FK(`roles`), `permission_id` FK(`permissions`) | `PK(role_id, permission_id)` |
| `sessions` | `token_hash` TEXT, `user_id` FK(`users`), `ip_address` TEXT, `user_agent` TEXT, `csrf_token` TEXT, `last_activity_at` DATETIME, `expires_at` DATETIME, `revoked_at` DATETIME | `UNIQUE(token_hash)`, `IDX(user_id)`, `IDX(expires_at)` |
| `otp_tokens` | `user_id` FK(`users`), `purpose` TEXT (`email_verify`), `code_hash` TEXT, `attempts` INT(0), `max_attempts` INT(5), `expires_at` DATETIME, `consumed_at` DATETIME | `IDX(user_id, purpose, expires_at)` |
| `password_reset_tokens` | `user_id` FK(`users`), `token_hash` TEXT, `expires_at` DATETIME, `used_at` DATETIME | `UNIQUE(token_hash)`, `IDX(user_id)` |

### 3.2 CMS, Navigation, Content & Settings

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `pages` `[SD]` | `slug` TEXT, `title` TEXT, `summary` TEXT, `body_html` TEXT *(sanitized)*, `template` TEXT, `status` TEXT (`draft`,`published`), `published_at` DATETIME | `UNIQUE(slug)`, `IDX(status)` |
| `page_sections` | `page_id` FK(`pages`), `section_key` TEXT, `title` TEXT, `content_json` JSON, `sort_order` INT, `is_active` INT(1) | `UNIQUE(page_id, section_key)`, `IDX(page_id, sort_order)` |
| `banners` `[SD]` | `title` TEXT, `subtitle` TEXT, `image_file_id` FK(`files`), `cta_label` TEXT, `cta_url` TEXT, `sort_order` INT, `starts_at` DATETIME, `ends_at` DATETIME, `is_active` INT(1) | `IDX(is_active, sort_order)` |
| `menus` | `code` TEXT (`primary`,`secondary`,`utility`,`footer`), `name` TEXT | `UNIQUE(code)` |
| `menu_items` | `menu_id` FK(`menus`), `parent_id` FK(`menu_items`, nullable), `label` TEXT, `url` TEXT, `open_in_new_tab` INT(0), `sort_order` INT, `is_active` INT(1) | `IDX(menu_id, parent_id, sort_order)` |
| `news_categories` | `slug` TEXT, `name` TEXT, `sort_order` INT | `UNIQUE(slug)` |
| `news` `[SD]` | `category_id` FK(`news_categories`), `slug` TEXT, `title` TEXT, `summary` TEXT, `body_html` TEXT, `attachment_file_id` FK(`files`), `is_featured` INT(0), `status` TEXT (`draft`,`published`), `published_at` DATETIME, `author_id` FK(`users`) | `UNIQUE(slug)`, `IDX(status, published_at)`, `IDX(category_id)` |
| `testimonials` `[SD]` | `name` TEXT, `designation` TEXT, `organization` TEXT, `category` TEXT, `quote` TEXT, `photo_file_id` FK(`files`), `status` TEXT (`pending`,`approved`,`rejected`), `is_featured` INT(0), `sort_order` INT | `IDX(status, category, is_featured)` |
| `leadership_members` | `group_type` TEXT (`founder`,`executive_board`,`national_advisory`,`international_advisory`), `name` TEXT, `role_title` TEXT, `affiliation` TEXT, `bio` TEXT, `photo_file_id` FK(`files`), `sort_order` INT, `is_active` INT(1) | `IDX(group_type, sort_order)` |
| `achievements` | `title` TEXT, `metric_value` TEXT, `description` TEXT, `year` INT, `sort_order` INT, `is_active` INT(1) | `IDX(sort_order)` |
| `site_settings` | `key` TEXT, `value` TEXT, `value_type` TEXT (`string`,`int`,`bool`,`json`), `is_public` INT(0), `description` TEXT, `updated_by` FK(`users`) | `UNIQUE(key)` — holds `journals_site_url`, offline payment instructions, social URLs |
| `seo_meta` | `entity_type` TEXT, `entity_id` INT, `path` TEXT, `meta_title` TEXT, `meta_description` TEXT, `canonical_url` TEXT, `og_title` TEXT, `og_description` TEXT, `og_image_url` TEXT, `noindex` INT(0) | `UNIQUE(entity_type, entity_id)` / `IDX(path)` |
| `newsletter_subscribers` | `email` TEXT, `status` TEXT (`active`,`unsubscribed`), `subscribed_at` DATETIME, `unsubscribed_at` DATETIME | `UNIQUE(email)` |
| `contact_messages` `[SD]` | `full_name` TEXT, `email` TEXT, `phone` TEXT, `subject` TEXT, `message` TEXT, `status` TEXT (`new`,`in_progress`,`resolved`,`closed`), `handled_by` FK(`users`), `notes` TEXT | `IDX(status, created_at)` |

### 3.3 Application Framework

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `application_forms` | `form_key` TEXT, `title` TEXT, `module` TEXT, `description` TEXT, `requires_login` INT(1), `fee_amount` NUMERIC(12,2) NULL, `fee_currency` TEXT('INR'), `fee_note` TEXT, `is_active` INT(1), `sort_order` INT | `UNIQUE(form_key)` |
| `form_fields` | `form_id` FK(`application_forms`), `section_key` TEXT, `section_title` TEXT, `field_key` TEXT, `label` TEXT, `field_type` TEXT (`text`,`textarea`,`email`,`select`,`radio`,`checkbox`,`number`,`date`,`file`), `is_required` INT(0), `options_json` JSON, `validation_json` JSON, `sort_order` INT | `UNIQUE(form_id, field_key)`, `IDX(form_id, sort_order)` |
| `applications` `[SD]` | `reference_no` TEXT, `form_id` FK(`application_forms`), `user_id` FK(`users`), `entity_type` TEXT, `entity_id` INT, `status` TEXT (`draft`,`submitted`,`under_review`,`approved`,`rejected`,`needs_changes`,`completed`,`withdrawn`), `answers_json` JSON, `referral_code` TEXT, `submitted_at` DATETIME, `decided_at` DATETIME, `decided_by` FK(`users`), `decision_note` TEXT | `UNIQUE(reference_no)`, `IDX(user_id, status)`, `IDX(form_id, status)` |
| `application_documents` | `application_id` FK(`applications`), `field_key` TEXT, `file_id` FK(`files`), `is_verified` INT(0), `verified_by` FK(`users`), `verified_at` DATETIME, `verification_note` TEXT | `IDX(application_id)` |
| `application_status_history` | `application_id` FK(`applications`), `from_status` TEXT, `to_status` TEXT, `actor_id` FK(`users`), `note` TEXT, `created_at` DATETIME | `IDX(application_id, created_at)` — append-only |

### 3.4 R&D and Laboratory

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `lab_services` `[SD]` | `category` TEXT (`rd`,`biologics`,`small_molecule`,`drug_discovery`,`advanced_analysis`,`equipment_reagents`), `slug` TEXT, `title` TEXT, `summary` TEXT, `specs_html` TEXT, `sample_info` TEXT, `sort_order` INT, `is_active` INT(1) | `UNIQUE(slug)`, `IDX(category, is_active)` |
| `lab_enquiries` `[SD]` | `reference_no` TEXT, `service_id` FK(`lab_services`, nullable), `user_id` FK(`users`, nullable), `full_name` TEXT, `organization` TEXT, `email` TEXT, `mobile` TEXT, `request_type` TEXT (`enquiry`,`quotation`), `sample_type` TEXT, `sample_count` INT, `description` TEXT, `attachment_ids_json` JSON, `status` TEXT (`new`,`in_progress`,`quoted`,`resolved`,`closed`) | `UNIQUE(reference_no)`, `IDX(email, reference_no)`, `IDX(status)` |
| `quotations` | `enquiry_id` FK(`lab_enquiries`), `quote_no` TEXT, `amount` NUMERIC(12,2), `currency` TEXT('INR'), `validity_date` DATE, `pdf_file_id` FK(`files`), `notes` TEXT, `issued_by` FK(`users`) | `UNIQUE(quote_no)`, `IDX(enquiry_id)` |

### 3.5 Internships, Training & Certifications

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `programs` `[SD]` | `program_type` TEXT (`internship`,`training`,`certification`,`fdp`,`assessment`), `slug` TEXT, `title` TEXT, `summary` TEXT, `description_html` TEXT, `eligibility_text` TEXT, `eligibility_rules_json` JSON, `duration_text` TEXT, `fee_amount` NUMERIC(12,2) NULL, `fee_currency` TEXT('INR'), `instructions` TEXT, `status` TEXT (`draft`,`open`,`closed`), `is_featured` INT(0) | `UNIQUE(slug)`, `IDX(program_type, status)` |
| `batches` | `program_id` FK(`programs`), `code` TEXT, `title` TEXT, `start_date` DATE, `end_date` DATE, `capacity` INT, `status` TEXT (`upcoming`,`active`,`completed`) | `UNIQUE(code)`, `IDX(program_id, status)` |
| `enrollments` `[SD]` | `batch_id` FK(`batches`), `user_id` FK(`users`), `application_id` FK(`applications`), `status` TEXT (`enrolled`,`completed`,`dropped`) | `UNIQUE(batch_id, user_id)` |
| `assessments` | `program_id` FK(`programs`), `title` TEXT, `max_score` NUMERIC(6,2), `pass_score` NUMERIC(6,2), `due_date` DATE | `IDX(program_id)` |
| `assessment_results` | `assessment_id` FK(`assessments`), `enrollment_id` FK(`enrollments`), `score` NUMERIC(6,2), `passed` INT(0), `graded_by` FK(`users`), `graded_at` DATETIME, `remarks` TEXT | `UNIQUE(assessment_id, enrollment_id)` |
| `certificates` | `certificate_no` TEXT, `user_id` FK(`users`), `holder_name` TEXT, `source_type` TEXT (`enrollment`,`event`), `source_id` INT, `program_title` TEXT, `issued_on` DATE, `pdf_file_id` FK(`files`), `status` TEXT (`valid`,`revoked`), `revoked_reason` TEXT, `revoked_by` FK(`users`), `issued_by` FK(`users`) | `UNIQUE(certificate_no)`, `IDX(user_id)`, `IDX(status)` |

### 3.6 Publishing & Books (Manual ISBN/DOI)

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `publication_services` `[SD]` | `slug` TEXT, `title` TEXT, `category` TEXT, `summary` TEXT, `details_html` TEXT, `sort_order` INT, `is_active` INT(1) | `UNIQUE(slug)` |
| `publication_packages` `[SD]` | `slug` TEXT, `name` TEXT, `price_amount` NUMERIC(12,2) NULL, `currency` TEXT('INR'), `features_json` JSON, `is_featured` INT(0), `is_active` INT(1), `sort_order` INT | `UNIQUE(slug)` — informational only |
| `publishing_enquiries` `[SD]` | `reference_no` TEXT, `user_id` FK(`users`, nullable), `applicant_json` JSON, `services_json` JSON, `research_json` JSON, `additional_json` JSON, `file_ids_json` JSON, `declaration_json` JSON, `contact_email` TEXT, `status` TEXT (`new`,`in_progress`,`quoted`,`resolved`,`closed`) | `UNIQUE(reference_no)`, `IDX(contact_email, reference_no)`, `IDX(status)` |
| `book_registrations` `[SD]` | `reference_no` TEXT, `user_id` FK(`users`), `application_id` FK(`applications`), `working_title` TEXT, `format` TEXT (`ebook`,`paperback`,`hardcover`,`audiobook`,`multiformat`), `status` TEXT | `UNIQUE(reference_no)`, `IDX(user_id)` |
| `authors` `[SD]` | `slug` TEXT, `full_name` TEXT, `designation` TEXT, `organization` TEXT, `bio` TEXT, `orcid` TEXT, `photo_file_id` FK(`files`), `is_spotlight` INT(0) | `UNIQUE(slug)` |
| `books` `[SD]` | `slug` TEXT, `title` TEXT, `category` TEXT, `isbn` TEXT *(manual)*, `doi` TEXT *(manual)*, `publisher` TEXT, `publication_year` INT, `format` TEXT, `summary` TEXT, `cover_file_id` FK(`files`), `purchase_links_json` JSON, `price_display` TEXT, `is_featured` INT(0), `status` TEXT (`draft`,`published`) | `UNIQUE(slug)`, `IDX(status, publication_year)`, `IDX(isbn)` |
| `book_authors` | `book_id` FK(`books`), `author_id` FK(`authors`), `author_order` INT | `PK(book_id, author_id)` |

### 3.7 Journals – Reference Links Only

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `journal_references` | `code` TEXT (`FHIMA`,`FERI`,`CRIN`,`CIBDI`,`FAAI`), `name` TEXT, `slug_external` TEXT (`fhim`,`feri`,`crin`,`cibdi`,`faai`), `description` TEXT, `home_url` TEXT, `about_url` TEXT, `submission_url` TEXT, `author_guidelines_url` TEXT, `peer_review_url` TEXT, `current_issue_url` TEXT, `archive_url` TEXT, `editorial_board_url` TEXT, `is_featured` INT(0), `sort_order` INT, `is_active` INT(1), `last_verified_at` DATETIME | `UNIQUE(code)` — URLs checked to start with `https://` |

### 3.8 Conferences & Events

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `events` `[SD]` | `event_type` TEXT (`conference`,`workshop`,`webinar`,`seminar`,`fdp`), `scope` TEXT (`national`,`international`), `slug` TEXT, `title` TEXT, `summary` TEXT, `description_html` TEXT, `venue` TEXT, `mode` TEXT (`onsite`,`online`,`hybrid`), `start_date` DATETIME, `end_date` DATETIME, `registration_deadline` DATE, `abstract_deadline` DATE, `fee_amount` NUMERIC(12,2) NULL, `fee_currency` TEXT('INR'), `is_free` INT(0), `banner_file_id` FK(`files`), `status` TEXT (`draft`,`upcoming`,`ongoing`,`past`,`cancelled`), `is_featured` INT(0) | `UNIQUE(slug)`, `IDX(event_type, status, start_date)` |
| `event_sessions` | `event_id` FK(`events`), `title` TEXT, `session_start` DATETIME, `session_end` DATETIME, `track` TEXT, `speaker_name` TEXT, `description` TEXT, `sort_order` INT | `IDX(event_id, session_start)` |
| `speakers` | `event_id` FK(`events`), `full_name` TEXT, `role_label` TEXT, `affiliation` TEXT, `bio` TEXT, `photo_file_id` FK(`files`), `sort_order` INT | `IDX(event_id, sort_order)` |
| `event_registrations` `[SD]` | `event_id` FK(`events`), `user_id` FK(`users`), `application_id` FK(`applications`), `ticket_type` TEXT, `attendance_status` TEXT (`registered`,`attended`,`absent`,`cancelled`) | `UNIQUE(event_id, user_id)` |
| `event_submissions` `[SD]` | `reference_no` TEXT, `event_id` FK(`events`), `user_id` FK(`users`), `submission_type` TEXT (`abstract`,`paper`,`speaker`), `title` TEXT, `presenting_author` TEXT, `co_authors_json` JSON, `track` TEXT, `presentation_type` TEXT (`oral`,`poster`), `abstract_text` TEXT, `keywords_json` JSON, `file_ids_json` JSON, `status` TEXT (`submitted`,`under_review`,`accepted`,`rejected`,`revision_requested`) | `UNIQUE(reference_no)`, `IDX(event_id, submission_type, status)` |
| `gallery_items` | `event_id` FK(`events`, nullable), `media_type` TEXT (`image`,`video_link`), `file_id` FK(`files`, nullable), `external_url` TEXT, `caption` TEXT, `sort_order` INT, `is_active` INT(1) | `IDX(event_id, sort_order)` |

### 3.9 Awards & Nominations

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `awards` `[SD]` | `slug` TEXT, `title` TEXT, `year` INT, `award_type` TEXT (`research`,`academic`,`institutional`,`professional`,`honorary_doctorate`), `summary` TEXT, `eligibility_html` TEXT, `guidelines_html` TEXT, `fee_amount` NUMERIC(12,2) NULL, `fee_currency` TEXT('INR'), `nomination_deadline` DATE, `status` TEXT (`draft`,`open`,`closed`), `is_featured` INT(0) | `UNIQUE(slug)`, `IDX(status, year)` |
| `award_categories` | `award_id` FK(`awards`), `name` TEXT, `subject_track` TEXT, `description` TEXT, `sort_order` INT | `IDX(award_id, sort_order)` |
| `nominations` `[SD]` | `reference_no` TEXT, `award_id` FK(`awards`), `category_id` FK(`award_categories`), `application_id` FK(`applications`), `user_id` FK(`users`), `nominee_type` TEXT (`individual`,`institution`), `nominee_name` TEXT, `nominee_email` TEXT, `status` TEXT (`submitted`,`under_review`,`approved`,`rejected`,`needs_changes`) | `UNIQUE(reference_no)`, `IDX(award_id, status)`, `IDX(nominee_email, reference_no)` |
| `award_winners` | `award_id` FK(`awards`), `category_id` FK(`award_categories`), `nomination_id` FK(`nominations`, nullable), `year` INT, `winner_name` TEXT, `affiliation` TEXT, `citation` TEXT, `photo_file_id` FK(`files`), `is_published` INT(0), `published_at` DATETIME | `IDX(year, is_published)` |

### 3.10 Manual Payment Records (No Gateway)

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `payment_records` | `reference_no` TEXT, `user_id` FK(`users`), `payable_type` TEXT (`application`,`event_registration`,`nomination`,`enrollment`,`book_registration`,`membership`), `payable_id` INT, `amount` NUMERIC(12,2), `currency` TEXT('INR'), `status` TEXT (`pending`,`paid`,`waived`), `payment_method_note` TEXT, `reference_note` TEXT, `verified_by` FK(`users`, nullable), `verified_at` DATETIME, `receipt_file_id` FK(`files`, nullable), `referral_code` TEXT | `UNIQUE(reference_no)`, `IDX(user_id, status)`, `IDX(payable_type, payable_id)` |

> **No hard deletes** on `payment_records` (retained 7 years). Every status transition requires `audit_logs` entry; `reference_note` mandatory when moving to `paid` or `waived`.

### 3.11 Collaboration, CurevitaHelp, Shop, Incubator, Affiliate & Health

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `collaboration_enquiries` `[SD]` | `reference_no` TEXT, `collaboration_type` TEXT (`academic`,`hospital`,`laboratory`,`industry`,`diagnostic_center`,`mou`), `institution_name` TEXT, `contact_name` TEXT, `email` TEXT, `mobile` TEXT, `tier` TEXT, `proposal_text` TEXT, `file_ids_json` JSON, `status` TEXT (`new`,`in_progress`,`approved`,`resolved`,`closed`) | `UNIQUE(reference_no)`, `IDX(email, reference_no)` |
| `opportunities` `[SD]` | `opportunity_type` TEXT (`job`,`research`,`fellowship`,`internship`,`walk_in`,`phd_admission`), `slug` TEXT, `title` TEXT, `organization` TEXT, `location` TEXT, `closing_date` DATE, `details_html` TEXT, `apply_url` TEXT, `status` TEXT (`draft`,`active`,`expired`) | `UNIQUE(slug)`, `IDX(opportunity_type, status, closing_date)` |
| `institutions` `[SD]` | `slug` TEXT, `name` TEXT, `institution_type` TEXT, `state` TEXT, `city` TEXT, `website_url` TEXT, `description` TEXT, `logo_file_id` FK(`files`), `submitted_by` FK(`users`, nullable), `status` TEXT (`pending`,`approved`,`rejected`) | `UNIQUE(slug)`, `IDX(status, state)` |
| `membership_plans` | `slug` TEXT, `name` TEXT, `price_amount` NUMERIC(12,2), `currency` TEXT('INR'), `duration_text` TEXT, `benefits_json` JSON, `is_active` INT(1), `sort_order` INT | `UNIQUE(slug)` — informational |
| `advertisement_enquiries` | `organization` TEXT, `contact_name` TEXT, `email` TEXT, `plan_id` FK(`membership_plans`, nullable), `message` TEXT, `status` TEXT | `IDX(status)` |
| `product_categories` | `slug` TEXT, `name` TEXT, `sort_order` INT | `UNIQUE(slug)` |
| `products` `[SD]` | `category_id` FK(`product_categories`), `slug` TEXT, `title` TEXT, `description` TEXT, `price_display` TEXT, `image_file_id` FK(`files`), `marketplace_links_json` JSON, `is_featured` INT(0), `is_active` INT(1) | `UNIQUE(slug)`, `IDX(category_id, is_active)` |
| `startups` `[SD]` | `slug` TEXT, `name` TEXT, `vertical` TEXT, `stage` TEXT (`pre_incubation`,`core_incubation`,`scale_up`), `summary` TEXT, `user_id` FK(`users`), `status` TEXT (`applied`,`active`,`graduated`,`rejected`), `is_public` INT(0) | `UNIQUE(slug)`, `IDX(vertical, stage, status)` |
| `founders` | `startup_id` FK(`startups`), `full_name` TEXT, `role_title` TEXT, `email` TEXT, `linkedin_url` TEXT, `bio` TEXT | `IDX(startup_id)` |
| `incubator_projects` `[SD]` | `startup_id` FK(`startups`), `title` TEXT, `summary` TEXT, `ip_status` TEXT, `funding_info` TEXT, `commercialization_stage` TEXT, `status` TEXT | `IDX(startup_id)` |
| `mentors` | `full_name` TEXT, `expertise` TEXT, `vertical` TEXT, `affiliation` TEXT, `bio` TEXT, `photo_file_id` FK(`files`), `is_active` INT(1) | `IDX(vertical, is_active)` |
| `mentor_assignments` | `project_id` FK(`incubator_projects`), `mentor_id` FK(`mentors`), `assigned_at` DATETIME | `PK(project_id, mentor_id)` |
| `milestones` | `project_id` FK(`incubator_projects`), `title` TEXT, `due_date` DATE, `progress_pct` INT(0), `status` TEXT (`pending`,`in_progress`,`completed`), `notes` TEXT | `IDX(project_id, status)` |
| `affiliates` `[SD]` | `user_id` FK(`users`), `program_type` TEXT, `status` TEXT (`pending`,`approved`,`suspended`), `approved_by` FK(`users`) | `UNIQUE(user_id, program_type)` |
| `referral_codes` | `affiliate_id` FK(`affiliates`), `code` TEXT, `commission_pct` NUMERIC(5,2), `is_active` INT(1) | `UNIQUE(code)` |
| `referrals` | `referral_code_id` FK(`referral_codes`), `referred_user_id` FK(`users`), `entity_type` TEXT, `entity_id` INT, `payment_record_id` FK(`payment_records`, nullable), `attributed_at` DATETIME | `IDX(referral_code_id)` |
| `commissions` | `referral_id` FK(`referrals`), `amount` NUMERIC(12,2), `currency` TEXT('INR'), `status` TEXT (`accrued`,`approved`,`paid`,`void`), `payout_request_id` FK(`payout_requests`, nullable) | `UNIQUE(referral_id)` |
| `payout_requests` | `affiliate_id` FK(`affiliates`), `amount` NUMERIC(12,2), `currency` TEXT('INR'), `status` TEXT (`pending`,`approved`,`paid`,`rejected`), `reference_note` TEXT, `processed_by` FK(`users`), `processed_at` DATETIME | `IDX(affiliate_id, status)` |
| `health_assessment_results` | `user_id` FK(`users`), `assessment_type` TEXT (`bmi`,`bmr_tdee`,`whr`,`body_fat`,`wellbeing`,`lifestyle`,`unified`), `inputs_json` JSON, `results_json` JSON, `consent_given` INT(1) CHECK(`consent_given=1`), `consent_at` DATETIME | `IDX(user_id, created_at)` — opt-in only |

### 3.12 Platform Services & Audit

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `files` `[SD]` | `uuid` TEXT, `original_name` TEXT, `stored_path` TEXT, `mime_type` TEXT, `size_bytes` INT, `sha256` TEXT, `purpose` TEXT (`application`,`enquiry`,`profile_photo`,`news_attachment`,`gallery`,`certificate`,`receipt`,`other`), `uploaded_by` FK(`users`, nullable), `is_public` INT(0) | `UNIQUE(uuid)`, `IDX(purpose, uploaded_by)` |
| `notifications` | `user_id` FK(`users`), `title` TEXT, `body` TEXT, `link_url` TEXT, `is_read` INT(0), `read_at` DATETIME | `IDX(user_id, is_read, created_at)` |
| `email_templates` | `code` TEXT, `name` TEXT, `subject` TEXT, `body_html` TEXT, `body_text` TEXT, `variables_json` JSON, `is_active` INT(1), `updated_by` FK(`users`) | `UNIQUE(code)` |
| `support_tickets` `[SD]` | `ticket_no` TEXT, `user_id` FK(`users`), `subject` TEXT, `category` TEXT, `status` TEXT (`open`,`in_progress`,`closed`), `closed_at` DATETIME | `UNIQUE(ticket_no)`, `IDX(user_id, status)` |
| `ticket_replies` | `ticket_id` FK(`support_tickets`), `author_id` FK(`users`), `is_staff` INT(0), `message` TEXT, `created_at` DATETIME | `IDX(ticket_id, created_at)` |
| `audit_logs` | `actor_id` FK(`users`, nullable), `actor_role` TEXT, `action` TEXT, `entity_type` TEXT, `entity_id` INT, `change_summary_json` JSON *(no secrets)*, `ip_address` TEXT, `user_agent` TEXT, `request_id` TEXT, `created_at` DATETIME | `IDX(created_at)`, `IDX(actor_id)`, `IDX(entity_type, entity_id)` — **append-only** |

---

## 4. Full-Text Search (SQLite FTS5)

Global search indexes published content using a single unified FTS5 virtual table kept synchronized via SQLite triggers (created in a dedicated Alembic migration using `op.execute()`):

```sql
CREATE VIRTUAL TABLE search_index USING fts5(
    entity_type UNINDEXED,     -- 'book' | 'event' | 'news' | 'program'
    entity_id   UNINDEXED,
    slug        UNINDEXED,
    title,
    summary,
    body,
    tokenize = 'porter unicode61'
);
```

**Security rule:** Always strip/escape FTS5 operators (`"`, `*`, `^`, `NEAR`, `OR`, `AND`, `NOT`, parentheses) from raw user queries and pass the sanitized token expression via SQLAlchemy bound parameters:

```sql
SELECT entity_type, entity_id, slug, title, snippet(search_index, 4, '<mark>', '</mark>', '…', 20) AS excerpt
FROM search_index
WHERE search_index MATCH :safe_query
  AND (:entity_type IS NULL OR entity_type = :entity_type)
ORDER BY rank
LIMIT :limit OFFSET :offset;
```

*(Note: `snippet(...)` output must be properly escaped before rendering or wrap plain text safely in Jinja2 without trusting raw HTML.)*

---

## 5. Data Retention & Backup Strategy

Retention periods align with [SCOPE.md](SCOPE.md#6-data-retention-policy):
- **Expired sessions / OTPs / reset tokens:** purged daily (expired + 7 days).
- **Unverified inactive accounts:** purged after 30 days.
- **Health assessment results:** opt-in only; deleted immediately on user request or after 1 year.
- **Enquiries:** personal data purged 3 years after closure.
- **Applications & docs:** retained 5 years after decision.
- **Payment records:** immutable ledger retained 7 years.
- **Certificates:** retained indefinitely (revoked flag instead of delete).
- **Audit logs:** append-only, retained 3 years online (7 years archived).

**Online Backup Procedure (cron daily):**
```bash
# Safe hot backup while WAL mode is active
sqlite3 /var/lib/curevita/db/curevita.db ".backup '/backups/curevita-$(date +%F).db'"
# Periodic integrity check on the backup copy
sqlite3 /backups/curevita-$(date +%F).db "PRAGMA integrity_check;"
```
Alternatively use `VACUUM INTO '/backups/curevita-YYYY-MM-DD.db';`. Archive `uploads/` alongside the DB snapshot, encrypt, store off-server (30 daily + 12 monthly), and test restores quarterly.

---

## 6. Seed Data (Phase 1)

`python -m app.scripts.seed` idempotently populates:
1. Five RBAC roles (`super_admin`, `admin`, `editor`, `reviewer`, `user`) + base permissions.
2. Default `super_admin` account (password read from env var, never hardcoded).
3. `menus` (`primary`, `secondary`, `utility`, `footer`) and default navigation items.
4. `site_settings` (`site_name`, `journals_site_url=https://curevitajournals.com`, placeholder contact/payment info).
5. `journal_references` with the **5 verified live URLs** (`FHIMA`/`fhim`, `FERI`/`feri`, `CRIN`/`crin`, `CIBDI`/`cibdi`, `FAAI`/`faai`).
6. Core `application_forms` definitions and starter `email_templates`.
