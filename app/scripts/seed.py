"""Idempotent database seed script for roles, permissions, settings, journals, and admin."""

import logging
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.core.templates import DEFAULT_NAVIGATION
from app.models.applications import ApplicationForm, FormField
from app.models.awards import Award, AwardCategory, AwardWinner
from app.models.cms import (
    Achievement,
    Banner,
    LeadershipMember,
    Menu,
    MenuItem,
    NewsCategory,
    NewsItem,
    SEOMeta,
    Testimonial,
)
from app.models.education import Batch, Certificate, Program
from app.models.events import Event, EventSession, GalleryItem, Speaker
from app.models.help import Institution, MembershipPlan, Opportunity
from app.models.identity import Permission, Role, User, user_roles
from app.models.incubator import (
    Founder,
    IncubatorProject,
    Mentor,
    MentorAssignment,
    Milestone,
    Startup,
)
from app.models.laboratory import LabService
from app.models.platform import EmailTemplate
from app.models.publishing import (
    Author,
    Book,
    BookAuthor,
    PublicationPackage,
    PublicationService,
)
from app.models.settings import JournalReference, SiteSetting
from app.models.shop import Product, ProductCategory
from app.services.notification_service import BUILTIN_TEMPLATES

logger = logging.getLogger(__name__)

DEFAULT_ROLES: list[tuple[str, str]] = [
    ("super_admin", "Full platform access including settings, roles, and audit logs"),
    ("admin", "Platform operations, user management, manual payment records, reports"),
    ("editor", "CMS, news, events, programs, laboratory, publishing, books, testimonials"),
    ("reviewer", "Review applications and award nominations"),
    ("user", "Standard registered user with access to own dashboard records"),
]

DEFAULT_PERMISSIONS: list[tuple[str, str]] = [
    ("cms.manage", "Create and edit CMS pages, menus, banners, news, and testimonials"),
    ("events.manage", "Manage events, registrations, submissions, gallery, and certificates"),
    ("programs.manage", "Manage internships, training, batches, enrollments, and results"),
    ("laboratory.manage", "Manage laboratory services, enquiries, and quotations"),
    ("publishing.manage", "Manage writing services, packages, enquiries, books, and authors"),
    ("journals.manage", "Manage external journal reference links (ADM11)"),
    ("awards.manage", "Manage awards, categories, tracks, and published winners"),
    ("nominations.review", "Review and approve/reject applications and nominations"),
    ("collaboration.manage", "Manage collaboration and MoU enquiries"),
    ("payments.verify", "Manually update payment record statuses with reference notes (ADM22)"),
    ("users.manage", "View and activate/deactivate user accounts (ADM03)"),
    ("roles.manage", "Assign or revoke user roles (super_admin only)"),
    ("reports.view", "View and export analytics and reports (ADM25)"),
    ("settings.manage", "Modify website settings (ADM26)"),
    ("audit.view", "View append-only audit logs (ADM27)"),
    ("tickets.reply", "Respond to user support tickets"),
]

ROLE_PERMISSION_MAP: dict[str, list[str]] = {
    "super_admin": [code for code, _ in DEFAULT_PERMISSIONS],
    "admin": [
        "cms.manage",
        "events.manage",
        "programs.manage",
        "laboratory.manage",
        "publishing.manage",
        "journals.manage",
        "awards.manage",
        "nominations.review",
        "collaboration.manage",
        "payments.verify",
        "users.manage",
        "reports.view",
        "tickets.reply",
    ],
    "editor": [
        "cms.manage",
        "events.manage",
        "programs.manage",
        "laboratory.manage",
        "publishing.manage",
        "awards.manage",
        "collaboration.manage",
        "tickets.reply",
    ],
    "reviewer": [
        "nominations.review",
    ],
    "user": [],
}

DEFAULT_SITE_SETTINGS: list[dict[str, object]] = [
    {
        "key": "site_name",
        "value": "Curevita Research",
        "value_type": "string",
        "is_public": True,
        "description": "Display name of the platform",
    },
    {
        "key": "site_tagline",
        "value": "Advancing Research, Academic Publishing, Education & Innovation",
        "value_type": "string",
        "is_public": True,
        "description": "Short tagline shown in header/SEO fallback",
    },
    {
        "key": "contact_email",
        "value": "info@curevita.org",
        "value_type": "string",
        "is_public": True,
        "description": "Primary public contact email (confirm before launch)",
    },
    {
        "key": "contact_phone",
        "value": "+91-79870-82627",
        "value_type": "string",
        "is_public": True,
        "description": "Primary public contact phone (confirm before launch)",
    },
    {
        "key": "journals_site_url",
        "value": "https://curevitajournals.com",
        "value_type": "string",
        "is_public": True,
        "description": "Base URL of the external Curevita Journals portal",
    },
    {
        "key": "erp_login_url",
        "value": "",
        "value_type": "string",
        "is_public": True,
        "description": "External ERP login URL (hide utility link while blank)",
    },
    {
        "key": "offline_payment_instructions",
        "value": (
            "Fees are paid offline/externally via bank transfer, UPI, or institutional purchase "
            "order. Never share card PINs or OTPs. Official account details will be confirmed "
            "by Curevita Research prior to launch."
        ),
        "value_type": "string",
        "is_public": True,
        "description": "Displayed alongside informational fees on applications and A11",
    },
    {
        "key": "social_links",
        "value": (
            '{"linkedin":"https://www.linkedin.com/company/curevita-research-pvt-ltd/",'
            '"youtube":"https://www.youtube.com/@curevitaresearch",'
            '"x":"https://x.com/curevitares"}'
        ),
        "value_type": "json",
        "is_public": True,
        "description": "Public social media links rendered in footer",
    },
]

# Verified live HTTP 200 on 2026-12-23 (note: FHIMA uses slug `fhim`, not `fhima`).
DEFAULT_JOURNALS: list[dict[str, object]] = [
    {
        "code": "FHIMA",
        "name": "Frontiers of Health Innovations and Medical Advances",
        "slug_external": "fhim",
        "description": (
            "International peer-reviewed journal focusing on medical technology, "
            "healthcare innovations, and clinical advancements."
        ),
        "sort_order": 1,
    },
    {
        "code": "FERI",
        "name": "Frontiers in Environmental Revolutionary Innovation",
        "slug_external": "feri",
        "description": (
            "International peer-reviewed journal advancing ecology, environmental health, "
            "and sustainable innovation."
        ),
        "sort_order": 2,
    },
    {
        "code": "CRIN",
        "name": "Curevita Research International Nexus",
        "slug_external": "crin",
        "description": (
            "Multidisciplinary international peer-reviewed journal connecting global research "
            "across scientific domains."
        ),
        "sort_order": 3,
    },
    {
        "code": "CIBDI",
        "name": "Curevita Innovation of BioData Intelligence",
        "slug_external": "cibdi",
        "description": (
            "International peer-reviewed journal exploring biological data, artificial "
            "intelligence, and computational approaches."
        ),
        "sort_order": 4,
    },
    {
        "code": "FAAI",
        "name": "Frontiers of Agri & Animal Innovation",
        "slug_external": "faai",
        "description": (
            "International peer-reviewed journal dedicated to agricultural sciences, "
            "animal husbandry, and sustainable farming."
        ),
        "sort_order": 5,
    },
]


def seed_roles_and_permissions(db: Session) -> dict[str, Role]:
    """Create default permissions and roles idempotently."""
    perm_map: dict[str, Permission] = {}
    for code, description in DEFAULT_PERMISSIONS:
        perm = db.scalar(select(Permission).where(Permission.code == code))
        if perm is None:
            perm = Permission(code=code, description=description)
            db.add(perm)
        perm_map[code] = perm

    role_map: dict[str, Role] = {}
    for name, description in DEFAULT_ROLES:
        role = db.scalar(select(Role).where(Role.name == name))
        if role is None:
            role = Role(name=name, description=description)
            db.add(role)
        role_map[name] = role

    db.flush()

    for role_name, perm_codes in ROLE_PERMISSION_MAP.items():
        role = role_map[role_name]
        existing_codes = {p.code for p in role.permissions}
        for code in perm_codes:
            if code not in existing_codes:
                role.permissions.append(perm_map[code])

    return role_map


def seed_site_settings(db: Session) -> int:
    """Create missing default site settings without overwriting admin edits."""
    created = 0
    for item in DEFAULT_SITE_SETTINGS:
        key = str(item["key"])
        if db.scalar(select(SiteSetting).where(SiteSetting.key == key)) is None:
            db.add(
                SiteSetting(
                    key=key,
                    value=str(item["value"]),
                    value_type=str(item["value_type"]),
                    is_public=bool(item["is_public"]),
                    description=str(item["description"]),
                )
            )
            created += 1
    return created


def seed_journal_references(db: Session) -> int:
    """Create missing verified external journal reference links (ADM11)."""
    base = settings.journals_site_url.rstrip("/")
    verified_at = datetime(2026, 12, 23, tzinfo=UTC)
    created = 0
    for item in DEFAULT_JOURNALS:
        code = str(item["code"])
        if db.scalar(select(JournalReference).where(JournalReference.code == code)) is None:
            slug = str(item["slug_external"])
            db.add(
                JournalReference(
                    code=code,
                    name=str(item["name"]),
                    slug_external=slug,
                    description=str(item["description"]),
                    home_url=f"{base}/{slug}/home",
                    about_url=f"{base}/{slug}/about",
                    submission_url=f"{base}/login",
                    author_guidelines_url=f"{base}/{slug}/home#submission-guidelines",
                    peer_review_url=f"{base}/{slug}/peer_reviewed",
                    current_issue_url=f"{base}/{slug}/current_issue",
                    archive_url=f"{base}/{slug}/archive",
                    editorial_board_url=f"{base}/{slug}/home#team",
                    is_featured=True,
                    sort_order=int(item["sort_order"]),
                    is_active=True,
                    last_verified_at=verified_at,
                )
            )
            created += 1
    return created


def seed_default_admin(
    db: Session,
    role_map: dict[str, Role],
    admin_email: str | None = None,
    admin_password: str | None = None,
    admin_name: str | None = None,
) -> bool:
    """Create default super_admin only when email and password are provided via env."""
    email = (admin_email if admin_email is not None else settings.seed_admin_email).strip().lower()
    password = admin_password if admin_password is not None else settings.seed_admin_password
    full_name = (
        admin_name if admin_name is not None else settings.seed_admin_name
    ).strip() or "System Administrator"

    if not email or not password:
        logger.warning(
            "Skipping default admin seed: set SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD in env."
        )
        return False

    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        if not existing.has_role("super_admin"):
            existing.roles.append(role_map["super_admin"])
            logger.info("Granted super_admin role to existing account: %s", email)
        if existing.deleted_at is not None or not existing.is_active:
            logger.warning(
                "Existing account %s matching SEED_ADMIN_EMAIL is inactive or soft-deleted.",
                email,
            )
        return False

    admin = User(
        full_name=full_name[:150],
        email=email,
        password_hash=hash_password(password),
        email_verified=True,
        is_active=True,
    )
    admin.roles.append(role_map["super_admin"])
    db.add(admin)
    return True


def ensure_default_super_admin(
    db: Session,
    *,
    app_settings: Settings | None = None,
) -> bool:
    """Ensure an active super_admin exists on server startup (idempotent, env-configured).

    Returns True only when a new super_admin user is created.
    """
    cfg = app_settings or settings
    try:
        active_super_id = db.scalar(
            select(User.id)
            .join(user_roles, user_roles.c.user_id == User.id)
            .join(Role, Role.id == user_roles.c.role_id)
            .where(
                Role.name == "super_admin",
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
            .limit(1)
        )
    except OperationalError:
        db.rollback()
        logger.warning(
            "Skipping default super_admin bootstrap: database schema not initialized "
            "(run `alembic upgrade head`)."
        )
        return False

    if active_super_id is not None:
        return False

    email = cfg.seed_admin_email.strip().lower()
    password = cfg.seed_admin_password
    if not email or not password:
        logger.warning(
            "No active super_admin exists. Set SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD "
            "in .env (or environment) and restart to create one automatically."
        )
        return False

    if len(password) < cfg.min_password_length:
        logger.warning(
            "SEED_ADMIN_PASSWORD is shorter than MIN_PASSWORD_LENGTH (%d); "
            "consider using a stronger password.",
            cfg.min_password_length,
        )

    role_map = seed_roles_and_permissions(db)
    created = seed_default_admin(
        db,
        role_map,
        admin_email=email,
        admin_password=password,
        admin_name=cfg.seed_admin_name,
    )
    db.commit()
    if created:
        logger.info("Created default super_admin user: %s", email)
    return created


def seed_email_templates(db: Session) -> int:
    """Create starter email templates idempotently without overwriting admin edits."""
    created = 0
    for code, tpl in BUILTIN_TEMPLATES.items():
        if db.scalar(select(EmailTemplate).where(EmailTemplate.code == code)) is None:
            db.add(
                EmailTemplate(
                    code=code,
                    name=tpl["name"],
                    subject=tpl["subject"],
                    body_text=tpl["body_text"],
                    body_html=tpl["body_html"],
                    variables_json=[],
                    is_active=True,
                )
            )
            created += 1
    return created


DEFAULT_NEWS_CATEGORIES: list[tuple[str, str]] = [
    ("announcement", "Announcements"),
    ("academic", "Academic"),
    ("research", "Research"),
    ("conference", "Conferences"),
    ("internship", "Internships"),
    ("recruitment", "Recruitment"),
    ("institutional", "Institutional"),
]

DEFAULT_SEO_META: list[dict[str, str]] = [
    {
        "path": "/",
        "meta_title": "Curevita Research – Research, Publishing, Education & Innovation",
        "meta_description": (
            "Curevita Research platform offering R&D & laboratory services, internships, "
            "academic writing & publishing, journal references, conferences, and awards."
        ),
    },
    {
        "path": "/contact",
        "meta_title": "Contact Us | Curevita Research",
        "meta_description": (
            "Contact Curevita Research for laboratory enquiries, publishing assistance, "
            "internships, conferences, collaborations, and support."
        ),
    },
    {
        "path": "/journals",
        "meta_title": "Books & Journals Portfolio | Curevita Research",
        "meta_description": (
            "Explore Curevita Research books and direct links to FHIMA, FERI, CRIN, CIBDI, "
            "and FAAI hosted on curevitajournals.com."
        ),
    },
]


def seed_cms_foundation(db: Session) -> dict[str, int]:
    """Seed menus, default menu items, news categories, and starter SEO metadata idempotently."""
    menus_created = 0
    menu_items_created = 0
    menu_labels = {
        "primary": "Primary Navigation",
        "secondary": "Secondary Navigation",
        "utility": "Utility Navigation",
    }
    for code, items in DEFAULT_NAVIGATION.items():
        menu = db.scalar(select(Menu).where(Menu.code == code))
        if menu is None:
            menu = Menu(code=code, name=menu_labels.get(code, code.title()))
            db.add(menu)
            db.flush()
            menus_created += 1

        existing_count = len(list(db.scalars(select(MenuItem).where(MenuItem.menu_id == menu.id))))
        if existing_count == 0:
            for order, item in enumerate(items, start=1):
                parent = MenuItem(
                    menu_id=menu.id,
                    label=str(item["label"]),
                    url=str(item["url"]),
                    open_in_new_tab=bool(item.get("open_in_new_tab", False)),
                    is_cta=bool(item.get("is_cta", False)),
                    sort_order=order,
                    is_active=True,
                )
                db.add(parent)
                db.flush()
                menu_items_created += 1
                for child_order, child in enumerate(item.get("children", []), start=1):
                    db.add(
                        MenuItem(
                            menu_id=menu.id,
                            parent_id=parent.id,
                            label=str(child["label"]),
                            url=str(child["url"]),
                            open_in_new_tab=bool(child.get("open_in_new_tab", False)),
                            is_cta=bool(child.get("is_cta", False)),
                            sort_order=child_order,
                            is_active=True,
                        )
                    )
                    menu_items_created += 1

    categories_created = 0
    for order, (slug, name) in enumerate(DEFAULT_NEWS_CATEGORIES, start=1):
        if db.scalar(select(NewsCategory).where(NewsCategory.slug == slug)) is None:
            db.add(NewsCategory(slug=slug, name=name, sort_order=order))
            categories_created += 1

    seo_created = 0
    for meta in DEFAULT_SEO_META:
        if db.scalar(select(SEOMeta).where(SEOMeta.path == meta["path"])) is None:
            db.add(
                SEOMeta(
                    path=meta["path"],
                    meta_title=meta["meta_title"],
                    meta_description=meta["meta_description"],
                    og_title=meta["meta_title"],
                    og_description=meta["meta_description"],
                )
            )
            seo_created += 1

    return {
        "menus_created": menus_created,
        "menu_items_created": menu_items_created,
        "news_categories_created": categories_created,
        "seo_meta_created": seo_created,
    }


def seed_cms_sample_content(db: Session) -> dict[str, int]:
    """Seed starter banner, achievements, leadership, news, and testimonials if empty."""
    now = datetime.now(UTC)
    created = {"banners": 0, "achievements": 0, "leadership": 0, "news": 0, "testimonials": 0}

    if db.scalar(select(Banner.id).limit(1)) is None:
        db.add(
            Banner(
                title="Advancing Research, Academic Publishing & Innovation",
                subtitle=(
                    "Research & laboratory services, internships, writing & book publishing, "
                    "conferences, awards, and translational incubation."
                ),
                cta_label="Apply Now",
                cta_url="/apply",
                sort_order=1,
                is_active=True,
            )
        )
        created["banners"] = 1

    if db.scalar(select(Achievement.id).limit(1)) is None:
        for order, (metric, title, desc) in enumerate(
            [
                ("5", "Peer-Reviewed Journals", "Hosted externally on curevitajournals.com"),
                ("6", "Incubation Verticals", "Biotech, Pharma, Lab, Clinical, Agri & AI"),
                ("12+", "Core Service Areas", "From lab analytics to academic publishing"),
                ("Global", "Research Network", "Scholars, universities & industry partners"),
            ],
            start=1,
        ):
            db.add(
                Achievement(
                    metric_value=metric,
                    title=title,
                    description=desc,
                    sort_order=order,
                    is_active=True,
                )
            )
            created["achievements"] += 1

    if db.scalar(select(LeadershipMember.id).limit(1)) is None:
        for order, (group, name, role_title, affiliation, bio) in enumerate(
            [
                (
                    "founder",
                    "Founder & Director (Update Profile)",
                    "Founder & Director",
                    "Curevita Research",
                    "Replace this placeholder profile in ADM04 with verified leadership details.",
                ),
                (
                    "executive_board",
                    "Executive Board Member (Placeholder)",
                    "Board Member",
                    "Curevita Research",
                    "Manage executive board profiles through the CMS admin panel.",
                ),
                (
                    "national_advisory",
                    "National Advisory Member (Placeholder)",
                    "Advisory Council",
                    "Partner University",
                    "Replace with confirmed national advisory council member details.",
                ),
                (
                    "international_advisory",
                    "International Advisory Member (Placeholder)",
                    "International Advisor",
                    "Global Partner Institution",
                    "Replace with confirmed international advisory council details.",
                ),
            ],
            start=1,
        ):
            db.add(
                LeadershipMember(
                    group_type=group,
                    name=name,
                    role_title=role_title,
                    affiliation=affiliation,
                    bio=bio,
                    sort_order=order,
                    is_active=True,
                )
            )
            created["leadership"] += 1

    if db.scalar(select(NewsItem.id).limit(1)) is None:
        cats = {c.slug: c.id for c in db.scalars(select(NewsCategory)).all()}
        for slug, title, cat_slug, summary, body, featured in (
            (
                "welcome-to-curevita-research-platform",
                "Welcome to the New Curevita Research Platform",
                "announcement",
                "Discover our streamlined portal for services, programs, publishing, and events.",
                "<p>We are pleased to launch the updated Curevita Research digital platform.</p>",
                True,
            ),
            (
                "explore-five-international-journals",
                "Explore Our Five International Peer-Reviewed Journals",
                "research",
                "Access FHIMA, FERI, CRIN, CIBDI, and FAAI directly on curevitajournals.com.",
                "<p>All Curevita journals are hosted externally on "
                '<a href="https://curevitajournals.com">curevitajournals.com</a>.</p>',
                True,
            ),
            (
                "upcoming-internship-and-fdp-calls",
                "Upcoming Internship & Faculty Development Calls",
                "internship",
                "Stay tuned for upcoming training cohorts, assessments, and certifications.",
                "<p>Program schedules and eligibility details will be published in Phase 2.</p>",
                False,
            ),
        ):
            db.add(
                NewsItem(
                    category_id=cats.get(cat_slug),
                    slug=slug,
                    title=title,
                    summary=summary,
                    body_html=body,
                    is_featured=featured,
                    status="published",
                    published_at=now,
                )
            )
            created["news"] += 1

    if db.scalar(select(Testimonial.id).limit(1)) is None:
        for order, (name, designation, org, category, quote, featured) in enumerate(
            [
                (
                    "Sample Author Profile",
                    "Assistant Professor",
                    "Partner University (Placeholder)",
                    "author",
                    "Clear editorial guidance and well-structured publishing support.",
                    True,
                ),
                (
                    "Sample Student Profile",
                    "Research Intern",
                    "Life Sciences Department (Placeholder)",
                    "student",
                    "Hands-on mentorship helped strengthen my research methodology skills.",
                    True,
                ),
                (
                    "Sample Institutional Partner",
                    "Dean of Research",
                    "Academic Institution (Placeholder)",
                    "institutional",
                    "Professional coordination for academic events and collaborative initiatives.",
                    False,
                ),
            ],
            start=1,
        ):
            db.add(
                Testimonial(
                    name=name,
                    designation=designation,
                    organization=org,
                    category=category,
                    quote=quote,
                    status="approved",
                    is_featured=featured,
                    sort_order=order,
                )
            )
            created["testimonials"] += 1

    return created


DEFAULT_LAB_SERVICES: list[dict[str, object]] = [
    {
        "category": "rd",
        "slug": "research-and-development",
        "title": "Research & Development",
        "summary": "Custom preclinical, translational, and multidisciplinary R&D project support.",
        "specs_html": (
            "<ul><li>Study design &amp; feasibility consultation</li>"
            "<li>Protocol development &amp; documentation</li>"
            "<li>Data analysis &amp; technical reporting</li></ul>"
        ),
        "sample_info": "Contact the team with project scope and sample matrix details.",
        "sort_order": 1,
    },
    {
        "category": "biologics",
        "slug": "biologics",
        "title": "Biologics Bioanalytical Laboratory",
        "summary": "PK, PD, biomarker, and immunogenicity testing for biologics and biosimilars.",
        "specs_html": (
            "<ul><li>Pharmacokinetic (PK) &amp; pharmacodynamic (PD) ligand-binding assays</li>"
            "<li>Anti-drug antibody (ADA) &amp; immunogenicity screening</li>"
            "<li>Cell-based potency &amp; characterization support</li></ul>"
        ),
        "sample_info": "Submit serum/plasma samples frozen on dry ice with sample manifest.",
        "sort_order": 2,
    },
    {
        "category": "small_molecule",
        "slug": "small-molecule",
        "title": "Small Molecule Laboratory",
        "summary": (
            "Method development, validation, and quantitative bioanalysis for small molecules."
        ),
        "specs_html": (
            "<ul><li>LC-MS/MS and HPLC method development &amp; validation</li>"
            "<li>Impurity profiling &amp; stability studies</li>"
            "<li>Quantitative bioequivalence &amp; PK sample analysis</li></ul>"
        ),
        "sample_info": "Provide reference standards, CoA, and storage requirements.",
        "sort_order": 3,
    },
    {
        "category": "drug_discovery",
        "slug": "drug-discovery",
        "title": "Drug Discovery & Cheminformatics",
        "summary": (
            "Computational screening, molecular docking, ADMET prediction, and target modeling."
        ),
        "specs_html": (
            "<ul><li>Virtual screening &amp; molecular docking studies</li>"
            "<li>Molecular dynamics simulation &amp; binding free energy analysis</li>"
            "<li>In-silico ADMET, QSAR &amp; pharmacophore modeling</li></ul>"
        ),
        "sample_info": "Digital inputs (SMILES, SDF, PDB IDs) accepted via enquiry upload.",
        "sort_order": 4,
    },
    {
        "category": "advanced_analysis",
        "slug": "advanced-analysis",
        "title": "Advanced Sample Analysis",
        "summary": "High-resolution microscopy, spectroscopy, chromatography, and NMR analysis.",
        "specs_html": (
            "<ul><li>SEM/TEM/optical microscopy &amp; imaging</li>"
            "<li>FTIR, UV-Vis, fluorescence &amp; Raman spectroscopy</li>"
            "<li>NMR &amp; thermal analysis characterization</li></ul>"
        ),
        "sample_info": "Indicate solid/liquid state, hazard status, and expected sample count.",
        "sort_order": 5,
    },
    {
        "category": "equipment_reagents",
        "slug": "equipment-reagents",
        "title": "Laboratory Equipment & Reagents",
        "summary": "Sourcing support for analytical instruments, chemicals, kits, and diagnostics.",
        "specs_html": (
            "<ul><li>Laboratory instruments &amp; benchtop consumables</li>"
            "<li>Analytical-grade chemicals, buffers &amp; reagents</li>"
            "<li>Diagnostic kits &amp; institutional procurement quotes</li></ul>"
        ),
        "sample_info": "Attach BOQ or specification list to receive a formal quotation.",
        "sort_order": 6,
    },
]


def seed_lab_services(db: Session) -> int:
    """Seed the six canonical R&D and Laboratory services idempotently (P18–P23)."""
    created = 0
    for item in DEFAULT_LAB_SERVICES:
        slug = str(item["slug"])
        if db.scalar(select(LabService).where(LabService.slug == slug)) is None:
            db.add(
                LabService(
                    category=str(item["category"]),
                    slug=slug,
                    title=str(item["title"]),
                    summary=str(item["summary"]),
                    specs_html=str(item["specs_html"]),
                    sample_info=str(item["sample_info"]),
                    sort_order=int(item["sort_order"]),
                    is_active=True,
                )
            )
            created += 1
    return created


DEFAULT_PROGRAMS: list[dict[str, object]] = [
    {
        "program_type": "internship",
        "slug": "research-methodology-internship",
        "title": "Research Methodology & Bioanalytics Internship",
        "summary": (
            "Guided 6-week internship covering study design, literature review, and lab workflows."
        ),
        "description_html": (
            "<ul><li>Hands-on research methodology &amp; data analysis</li>"
            "<li>Mentor-guided mini project &amp; report</li>"
            "<li>Verifiable completion certificate (P31)</li></ul>"
        ),
        "eligibility_text": (
            "Open to UG/PG students in Biotechnology, Pharmacy, Life Sciences, or allied fields."
        ),
        "eligibility_rules_json": {
            "min_qualification": "ug",
            "disciplines": [
                "biotechnology",
                "pharmacy",
                "life science",
                "microbiology",
                "chemistry",
            ],
        },
        "duration_text": "6 Weeks",
        "fee_amount": Decimal("2500.00"),
        "instructions": (
            "Submit your application and optional CV. Fee is paid offline after approval."
        ),
        "is_featured": True,
        "batch_code": "INT-2026-B1",
        "batch_title": "Winter Cohort 2026",
    },
    {
        "program_type": "training",
        "slug": "lcms-bioanalysis-training",
        "title": "LC-MS/MS Method Development Training",
        "summary": (
            "Intensive practical training on chromatographic method development and validation."
        ),
        "description_html": (
            "<p>Covers sample preparation, calibration, validation parameters, and reporting.</p>"
        ),
        "eligibility_text": (
            "UG/PG students, scholars, and working professionals in Pharma or Chemistry."
        ),
        "eligibility_rules_json": {"min_qualification": "ug"},
        "duration_text": "2 Weeks",
        "fee_amount": Decimal("4000.00"),
        "instructions": "Offline payment instructions are shared upon application confirmation.",
        "is_featured": True,
        "batch_code": "TRN-2026-B1",
        "batch_title": "January 2027 Batch",
    },
    {
        "program_type": "certification",
        "slug": "scientific-writing-certification",
        "title": "Certificate in Scientific Writing & Ethics",
        "summary": (
            "Structured certification covering manuscripts, citation ethics, and peer review."
        ),
        "description_html": (
            "<p>Ideal for scholars preparing research papers, reviews, or theses.</p>"
        ),
        "eligibility_text": "Open to UG/PG students, PhD scholars, and faculty across disciplines.",
        "eligibility_rules_json": {"min_qualification": "ug"},
        "duration_text": "4 Weeks",
        "fee_amount": Decimal("1500.00"),
        "instructions": "Complete the assessment to earn a verifiable certificate.",
        "is_featured": True,
        "batch_code": "CERT-2026-B1",
        "batch_title": "Q1 2027 Cohort",
    },
    {
        "program_type": "fdp",
        "slug": "academic-ai-research-fdp",
        "title": "Faculty Development Program: AI in Academic Research",
        "summary": (
            "One-week FDP on responsible computational tools, reproducibility, and publishing."
        ),
        "description_html": "<p>Designed for educators and research supervisors.</p>",
        "eligibility_text": "Open to PG scholars, PhD candidates, and teaching faculty.",
        "eligibility_rules_json": {"min_qualification": "pg"},
        "duration_text": "1 Week",
        "fee_amount": Decimal("1200.00"),
        "instructions": "Participation certificates are issued upon attendance and feedback.",
        "is_featured": False,
        "batch_code": "FDP-2026-B1",
        "batch_title": "Faculty Batch 2026",
    },
    {
        "program_type": "assessment",
        "slug": "national-research-aptitude-assessment",
        "title": "Online Research Aptitude Assessment",
        "summary": (
            "Skill evaluation covering research ethics, biostatistics, and experimental design."
        ),
        "description_html": (
            "<p>Free diagnostic academic assessment with digital certificate option.</p>"
        ),
        "eligibility_text": "Open to diploma, UG, PG students, and researchers.",
        "eligibility_rules_json": {"min_qualification": "diploma"},
        "duration_text": "90 Minutes",
        "fee_amount": None,
        "instructions": "Register to receive your scheduled assessment window.",
        "is_featured": False,
        "batch_code": "ASM-2026-B1",
        "batch_title": "Open Assessment Cycle",
    },
]


def seed_education_data(db: Session) -> dict[str, int]:
    """Seed starter programs, batches, and a sample verifiable certificate idempotently."""
    programs_created = 0
    for item in DEFAULT_PROGRAMS:
        slug = str(item["slug"])
        prog = db.scalar(select(Program).where(Program.slug == slug))
        if prog is None:
            prog = Program(
                program_type=str(item["program_type"]),
                slug=slug,
                title=str(item["title"]),
                summary=str(item["summary"]),
                description_html=str(item["description_html"]),
                eligibility_text=str(item["eligibility_text"]),
                eligibility_rules_json=dict(item["eligibility_rules_json"]),
                duration_text=str(item["duration_text"]),
                fee_amount=item["fee_amount"],
                fee_currency="INR",
                instructions=str(item["instructions"]),
                status="open",
                is_featured=bool(item["is_featured"]),
            )
            db.add(prog)
            db.flush()
            programs_created += 1

        batch_code = str(item["batch_code"])
        if db.scalar(select(Batch).where(Batch.code == batch_code)) is None:
            db.add(
                Batch(
                    program_id=prog.id,
                    code=batch_code,
                    title=str(item["batch_title"]),
                    start_date=date(2027, 1, 15),
                    end_date=date(2027, 2, 28),
                    capacity=50,
                    status="upcoming",
                )
            )

    certs_created = 0
    sample_cert_no = "CRN-CERT-2026-000001"
    if db.scalar(select(Certificate).where(Certificate.certificate_no == sample_cert_no)) is None:
        db.add(
            Certificate(
                certificate_no=sample_cert_no,
                holder_name="Sample Certificate Holder",
                source_type="program",
                program_title="Certificate in Scientific Writing & Ethics",
                issued_on=date(2026, 12, 1),
                status="valid",
            )
        )
        certs_created = 1

    return {"programs_created": programs_created, "certificates_created": certs_created}


def seed_publishing_data(db: Session) -> dict[str, int]:
    """Seed canonical Writing & Publishing services (P32–P39), packages (P40), and authors."""
    services_data: list[dict[str, object]] = [
        {
            "slug": "writing-services",
            "title": "Academic Writing Services",
            "category": "writing",
            "summary": "Structured scientific and technical writing support across life sciences.",
            "details_html": (
                "<p>We assist researchers, clinicians, and doctoral scholars with clear, "
                "publication-ready scientific documentation, technical reports, white papers, "
                "and structured research summaries adhering to international ethics standards.</p>"
                "<ul><li>Subject-matter aligned drafting &amp; formatting</li>"
                "<li>Citation styling (APA, Vancouver, IEEE, Harvard)</li>"
                "<li>Plagiarism-aware originality review</li></ul>"
            ),
            "turnaround_text": "7–14 business days",
            "sort_order": 1,
        },
        {
            "slug": "manuscript-writing",
            "title": "Manuscript Preparation",
            "category": "writing",
            "summary": (
                "End-to-end IMRaD manuscript structuring tailored for peer-reviewed journals."
            ),
            "details_html": (
                "<p>From experimental notes to submission-ready drafts, our editorial team helps "
                "organize Introduction, Methods, Results, and Discussion sections with accurate "
                "figures, tables, and cover letters.</p>"
                "<p>Note: Final journal submissions are performed externally on the respective "
                "journal portal (e.g., <strong>curevitajournals.com</strong>).</p>"
            ),
            "turnaround_text": "10–21 business days",
            "sort_order": 2,
        },
        {
            "slug": "literature-review",
            "title": "Literature Review Support",
            "category": "writing",
            "summary": (
                "Systematic, narrative, and scoping literature reviews with critical synthesis."
            ),
            "details_html": (
                "<p>Comprehensive database search planning, screening matrices, PRISMA-aligned "
                "flowcharts, and critical thematic synthesis to establish strong research gaps.</p>"
            ),
            "turnaround_text": "10–18 business days",
            "sort_order": 3,
        },
        {
            "slug": "thesis-support",
            "title": "Thesis & Dissertation Support",
            "category": "writing",
            "summary": (
                "Guidance, formatting, chapter structuring, and proofreading for PG/PhD theses."
            ),
            "details_html": (
                "<p>University-compliant thesis formatting, synopsis preparation, bibliography "
                "management, and language refinement for Master's and Doctoral scholars.</p>"
            ),
            "turnaround_text": "2–4 weeks",
            "sort_order": 4,
        },
        {
            "slug": "editing-proofreading",
            "title": "Editing & Proofreading",
            "category": "editing",
            "summary": (
                "Native-level language polishing, grammar check, and formatting verification."
            ),
            "details_html": (
                "<p>Multi-stage copyediting focusing on clarity, academic tone, terminology "
                "consistency, reference accuracy, and target-template compliance.</p>"
            ),
            "turnaround_text": "3–7 business days",
            "sort_order": 5,
        },
        {
            "slug": "book-publishing",
            "title": "Book Publishing (ISBN / DOI)",
            "category": "publishing",
            "summary": "Print and digital book production with manual ISBN/DOI assignment support.",
            "details_html": (
                "<p>Complete editorial production for edited volumes, textbooks, and monographs: "
                "typesetting, cover design, ISBN/DOI registration coordination, and global catalog "
                "listing with purchase links.</p>"
            ),
            "turnaround_text": "3–6 weeks",
            "sort_order": 6,
        },
        {
            "slug": "audio-books",
            "title": "Audio Book Publishing",
            "category": "publishing",
            "summary": (
                "Narration, studio mastering, and distribution preparation for research titles."
            ),
            "details_html": (
                "<p>Convert academic books, lecture series, and reference guides into accessible, "
                "high-clarity audiobooks with chapter markers and metadata packaging.</p>"
            ),
            "turnaround_text": "3–5 weeks",
            "sort_order": 7,
        },
        {
            "slug": "multiformat",
            "title": "Multiformat Publishing",
            "category": "publishing",
            "summary": (
                "Unified release across paperback, hardcover, eBook, audio, and video briefs."
            ),
            "details_html": (
                "<p>Reach students and institutions everywhere by packaging your work across "
                "print, EPUB/PDF eBooks, narrated audio summaries, and visual companion decks.</p>"
            ),
            "turnaround_text": "4–8 weeks",
            "sort_order": 8,
        },
    ]

    services_created = 0
    for item in services_data:
        if (
            db.scalar(select(PublicationService).where(PublicationService.slug == item["slug"]))
            is None
        ):
            db.add(PublicationService(**item, is_active=True))
            services_created += 1

    packages_data: list[dict[str, object]] = [
        {
            "slug": "starter-edit",
            "name": "Starter Edit",
            "tagline": "Fast language editing and formatting check for ready drafts.",
            "price_amount": Decimal("3500.00"),
            "currency": "INR",
            "features_json": [
                "Grammar, clarity & tone copyediting",
                "Reference style check",
                "Formatting compliance report",
                "1 round of revision support",
            ],
            "is_featured": False,
            "sort_order": 1,
        },
        {
            "slug": "manuscript-pro",
            "name": "Manuscript Pro",
            "tagline": "Comprehensive preparation for peer-reviewed journal submissions.",
            "price_amount": Decimal("9500.00"),
            "currency": "INR",
            "features_json": [
                "Full IMRaD structure refinement",
                "Substantive scientific editing",
                "Figure & table formatting",
                "Cover letter drafting",
                "2 rounds of revision support",
            ],
            "is_featured": True,
            "sort_order": 2,
        },
        {
            "slug": "standard-book",
            "name": "Standard Book (ISBN/DOI)",
            "tagline": "Complete print & eBook publishing with catalog listing.",
            "price_amount": Decimal("18000.00"),
            "currency": "INR",
            "features_json": [
                "Professional typesetting & layout",
                "Custom front & back cover design",
                "Manual ISBN & DOI coordination",
                "Print-ready PDF + eBook edition",
                "Catalog listing & author spotlight",
            ],
            "is_featured": True,
            "sort_order": 3,
        },
        {
            "slug": "multiformat-prestige",
            "name": "Multiformat Prestige",
            "tagline": "Hardcover, paperback, eBook, audio book & promotional kit.",
            "price_amount": None,
            "currency": "INR",
            "features_json": [
                "Everything in Standard Book",
                "Hardcover + paperback editions",
                "Audio book narration & mastering",
                "Video summary companion deck",
                "Dedicated editorial coordinator",
            ],
            "is_featured": False,
            "sort_order": 4,
        },
    ]

    packages_created = 0
    for pkg in packages_data:
        if (
            db.scalar(select(PublicationPackage).where(PublicationPackage.slug == pkg["slug"]))
            is None
        ):
            db.add(PublicationPackage(**pkg, is_active=True))
            packages_created += 1

    authors_created = 0
    if db.scalar(select(Author).limit(1)) is None:
        sample_authors = [
            {
                "slug": "dr-meera-kulkarni-sample",
                "full_name": "Dr. Meera Kulkarni",
                "designation": "Professor of Pharmacology (Sample Profile)",
                "organization": "Placeholder Institute of Pharmaceutical Sciences",
                "bio": (
                    "Placeholder author bio — replace with verified author profile before launch."
                ),
                "orcid": "0000-0000-0000-0001",
                "books_count": 3,
                "is_spotlight": True,
                "sort_order": 1,
            },
            {
                "slug": "dr-arjun-deshmukh-sample",
                "full_name": "Dr. Arjun Deshmukh",
                "designation": "Senior Scientist, BioData (Sample Profile)",
                "organization": "Placeholder Genomics Research Centre",
                "bio": "Placeholder author bio highlighting computational biology monographs.",
                "orcid": "0000-0000-0000-0002",
                "books_count": 2,
                "is_spotlight": True,
                "sort_order": 2,
            },
            {
                "slug": "dr-priya-nair-sample",
                "full_name": "Dr. Priya Nair",
                "designation": "Associate Professor, Environmental Sciences (Sample Profile)",
                "organization": "Placeholder University",
                "bio": "Placeholder author bio covering sustainable chemistry textbooks.",
                "orcid": "",
                "books_count": 1,
                "is_spotlight": True,
                "sort_order": 3,
            },
        ]
        for auth_data in sample_authors:
            db.add(Author(**auth_data, is_active=True))
            authors_created += 1

    return {
        "pub_services_created": services_created,
        "pub_packages_created": packages_created,
        "authors_created": authors_created,
        "books_created": _seed_sample_books(db),
    }


def _seed_sample_books(db: Session) -> int:
    """Seed two placeholder published books for P53 & Home showcase (replace before launch)."""
    if db.scalar(select(Book).limit(1)) is not None:
        return 0
    authors = list(db.scalars(select(Author).order_by(Author.sort_order).limit(2)).all())
    books_data: list[dict[str, object]] = [
        {
            "slug": "principles-of-bioanalytical-research-sample",
            "title": "Principles of Bioanalytical Research (Sample Edition)",
            "category": "Pharmaceutical Sciences",
            "isbn": "978-0-00-000001-1",
            "doi": "10.0000/curevita.book.sample01",
            "publisher": "Curevita Research Press",
            "publication_year": 2026,
            "format": "Paperback / eBook",
            "summary": (
                "Placeholder catalog entry covering LC-MS/MS method validation, "
                "stability studies, and regulatory compliance workflows."
            ),
            "price_display": "INR 850 (Indicative)",
            "purchase_links_json": [
                {"label": "Publisher Direct", "url": "https://curevita.org/publishing/enquiry"},
            ],
            "is_featured": True,
            "status": "published",
        },
        {
            "slug": "biodata-intelligence-foundations-sample",
            "title": "BioData Intelligence Foundations (Sample Edition)",
            "category": "Computational Biology",
            "isbn": "978-0-00-000002-8",
            "doi": "10.0000/curevita.book.sample02",
            "publisher": "Curevita Research Press",
            "publication_year": 2026,
            "format": "Hardcover / eBook / Audio",
            "summary": (
                "Placeholder catalog entry exploring reproducible bioinformatics pipelines, "
                "machine learning in genomics, and FAIR scientific datasets."
            ),
            "price_display": "INR 1,100 (Indicative)",
            "purchase_links_json": [
                {"label": "Publisher Direct", "url": "https://curevita.org/publishing/enquiry"},
            ],
            "is_featured": True,
            "status": "published",
        },
    ]
    created = 0
    for idx, bdata in enumerate(books_data):
        book = Book(**bdata)
        db.add(book)
        db.flush()
        if idx < len(authors):
            db.add(BookAuthor(book_id=book.id, author_id=authors[idx].id, author_order=1))
        created += 1
    return created


def seed_application_forms(db: Session) -> int:
    """Seed configurable Application Framework forms for existing modules."""
    forms_spec: list[dict[str, object]] = [
        {
            "form_key": "internship",
            "title": "Internship & Training Application",
            "module": "education",
            "description": "Unified application form for internships, training, FDPs & certs.",
            "requires_login": False,
            "fee_amount": None,
            "fee_note": "Program-specific informational fees are shown on each program page.",
            "sort_order": 1,
            "fields": [
                ("applicant", "Applicant", "full_name", "Full Name", "text", True, []),
                ("applicant", "Applicant", "email", "Email Address", "email", True, []),
                ("applicant", "Applicant", "qualification", "Qualification", "text", True, []),
                ("applicant", "Applicant", "discipline", "Discipline", "text", False, []),
                ("details", "Details", "statement", "Statement of Purpose", "textarea", False, []),
                ("docs", "Documents", "cv", "CV / Resume", "file", False, []),
            ],
        },
        {
            "form_key": "collaboration",
            "title": "Institutional Collaboration & MoU Enquiry",
            "module": "collaboration",
            "description": "Partnership & MoU request backed by the Application Framework.",
            "requires_login": False,
            "fee_amount": None,
            "fee_note": "No fee for submitting a partnership enquiry.",
            "sort_order": 2,
            "fields": [
                (
                    "org",
                    "Organization",
                    "collaboration_type",
                    "Collaboration Type",
                    "select",
                    True,
                    [
                        {"value": "academic", "label": "Academic"},
                        {"value": "hospital", "label": "Hospital"},
                        {"value": "laboratory", "label": "Laboratory"},
                        {"value": "industry", "label": "Industry"},
                        {"value": "mou", "label": "MoU"},
                    ],
                ),
                ("org", "Organization", "institution_name", "Institution Name", "text", True, []),
                ("org", "Organization", "contact_name", "Contact Person", "text", True, []),
                ("org", "Organization", "email", "Official Email", "email", True, []),
                ("proposal", "Proposal", "proposal_text", "Proposal Summary", "textarea", True, []),
                ("docs", "Documents", "proposal_document", "Proposal / LoI", "file", False, []),
            ],
        },
        {
            "form_key": "publishing_enquiry",
            "title": "Writing & Publishing Enquiry",
            "module": "publishing",
            "description": "Six-section academic writing, editing, and book publishing enquiry.",
            "requires_login": False,
            "fee_amount": None,
            "fee_note": "Package pricing is informational; final quotations are settled offline.",
            "sort_order": 3,
            "fields": [
                ("applicant", "Applicant", "full_name", "Full Name", "text", True, []),
                ("applicant", "Applicant", "email", "Email Address", "email", True, []),
                ("manuscript", "Manuscript", "working_title", "Working Title", "text", True, []),
                ("docs", "Documents", "manuscript_doc", "Outline / Draft", "file", False, []),
            ],
        },
        {
            "form_key": "book_registration",
            "title": "Book Publication Registration",
            "module": "publishing",
            "description": "Authenticated book publication proposal and ISBN/DOI registration.",
            "requires_login": True,
            "fee_amount": None,
            "fee_note": "Final book production fees are quoted and settled offline.",
            "sort_order": 4,
            "fields": [
                ("book", "Book Details", "working_title", "Working Title", "text", True, []),
                ("book", "Book Details", "format", "Format", "text", True, []),
                ("book", "Book Details", "synopsis", "Synopsis", "textarea", True, []),
                ("docs", "Documents", "book_proposal", "Proposal / TOC", "file", False, []),
            ],
        },
        {
            "form_key": "event_registration",
            "title": "Conference & Event Registration",
            "module": "events",
            "description": "Unified registration form for conferences, workshops, webinars & FDPs.",
            "requires_login": True,
            "fee_amount": None,
            "fee_note": "Event-specific informational fees are shown on each event page.",
            "sort_order": 5,
            "fields": [
                ("participant", "Participant", "participant_name", "Full Name", "text", True, []),
                ("participant", "Participant", "ticket_type", "Ticket Category", "text", True, []),
                ("participant", "Participant", "organization", "Organization", "text", False, []),
            ],
        },
        {
            "form_key": "award_nomination",
            "title": "Award & Honorary Doctorate Nomination",
            "module": "awards",
            "description": (
                "Individual or institutional nomination linked to Application Framework."
            ),
            "requires_login": True,
            "fee_amount": None,
            "fee_note": "Award-specific informational fees are displayed on each award page.",
            "sort_order": 6,
            "fields": [
                ("nominee", "Nominee", "nominee_name", "Nominee Name", "text", True, []),
                ("nominee", "Nominee", "nominee_email", "Nominee Email", "email", True, []),
                ("nominee", "Nominee", "nominee_type", "Nominee Type", "text", True, []),
                ("docs", "Documents", "nomination_doc", "Supporting Dossier", "file", False, []),
            ],
        },
    ]

    created = 0
    for spec in forms_spec:
        existing = db.scalar(
            select(ApplicationForm).where(ApplicationForm.form_key == spec["form_key"])
        )
        if existing is not None:
            continue
        form = ApplicationForm(
            form_key=str(spec["form_key"]),
            title=str(spec["title"]),
            module=str(spec["module"]),
            description=str(spec["description"]),
            requires_login=bool(spec["requires_login"]),
            fee_amount=spec["fee_amount"],
            fee_note=str(spec["fee_note"]),
            sort_order=int(spec["sort_order"]),  # type: ignore[arg-type]
            is_active=True,
        )
        db.add(form)
        db.flush()
        for idx, (sec_k, sec_t, f_k, label, f_type, req, opts) in enumerate(spec["fields"], 1):  # type: ignore[arg-type]
            db.add(
                FormField(
                    form_id=form.id,
                    section_key=sec_k,
                    section_title=sec_t,
                    field_key=f_k,
                    label=label,
                    field_type=f_type,
                    is_required=req,
                    options_json=opts,
                    sort_order=idx,
                )
            )
        created += 1
    return created


def seed_events_data(db: Session) -> int:
    """Seed starter conferences, workshops, webinars, sessions, speakers, and gallery."""
    if db.scalar(select(Event).limit(1)) is not None:
        return 0
    events_spec: list[dict[str, object]] = [
        {
            "event_type": "conference",
            "scope": "international",
            "slug": "icbr-2027-international-conference",
            "title": "International Conference on Biomedical & Pharma Research 2027",
            "summary": (
                "Flagship hybrid symposium covering drug discovery, bioanalytics, "
                "and AI-assisted clinical research."
            ),
            "description_html": (
                "<p>Join researchers, clinicians, and industry leaders for keynote talks, "
                "oral presentations, and poster tracks.</p>"
            ),
            "venue": "New Delhi & Online Hybrid",
            "mode": "hybrid",
            "start_date": datetime(2027, 3, 18, 9, 0, tzinfo=UTC),
            "end_date": datetime(2027, 3, 19, 17, 0, tzinfo=UTC),
            "registration_deadline": date(2027, 3, 10),
            "abstract_deadline": date(2027, 2, 20),
            "fee_amount": Decimal("2500.00"),
            "fee_currency": "INR",
            "fee_note": "Informational delegate fee — collected offline after registration.",
            "is_free": False,
            "status": "upcoming",
            "is_featured": True,
        },
        {
            "event_type": "workshop",
            "scope": "national",
            "slug": "lc-ms-bioanalytical-workshop-2027",
            "title": "Hands-On Workshop: LC-MS/MS Bioanalytical Method Validation",
            "summary": "Practical regulatory workflow workshop for PG/PhD scholars and QC teams.",
            "description_html": "<p>Step-by-step protocol design and data integrity review.</p>",
            "venue": "Curevita Training Lab, Indore",
            "mode": "onsite",
            "start_date": datetime(2027, 2, 12, 10, 0, tzinfo=UTC),
            "end_date": datetime(2027, 2, 12, 16, 0, tzinfo=UTC),
            "registration_deadline": date(2027, 2, 5),
            "fee_amount": Decimal("1200.00"),
            "fee_currency": "INR",
            "is_free": False,
            "status": "upcoming",
            "is_featured": False,
        },
        {
            "event_type": "webinar",
            "scope": "international",
            "slug": "open-science-publishing-webinar-2027",
            "title": "Free Webinar: Ethics in Academic Publishing & Manuscript Preparation",
            "summary": "Live interactive session on peer review readiness and research integrity.",
            "description_html": (
                "<p>Open to faculty, doctoral scholars, and students worldwide.</p>"
            ),
            "venue": "Online Live Stream",
            "mode": "online",
            "start_date": datetime(2027, 1, 25, 11, 0, tzinfo=UTC),
            "end_date": datetime(2027, 1, 25, 12, 30, tzinfo=UTC),
            "registration_deadline": date(2027, 1, 24),
            "fee_amount": None,
            "is_free": True,
            "status": "upcoming",
            "is_featured": True,
        },
    ]
    created = 0
    for idx, spec in enumerate(events_spec):
        ev = Event(**spec)
        db.add(ev)
        db.flush()
        if idx == 0:
            db.add(
                EventSession(
                    event_id=ev.id,
                    title="Keynote: Next-Generation Biologics Validation",
                    session_start=datetime(2027, 3, 18, 10, 0, tzinfo=UTC),
                    track="Biologics",
                    speaker_name="Sample Keynote Speaker",
                    description="Overview of analytical comparability frameworks.",
                    sort_order=1,
                )
            )
            db.add(
                Speaker(
                    event_id=ev.id,
                    full_name="Dr. Sample Keynote Speaker",
                    role_label="Keynote Speaker (Placeholder)",
                    affiliation="Placeholder Research University",
                    bio="Replace with confirmed speaker biography before launch.",
                    sort_order=1,
                )
            )
            db.add(
                GalleryItem(
                    event_id=ev.id,
                    media_type="video_link",
                    external_url="https://www.youtube.com/@curevitaresearch",
                    caption="Conference highlight channel (placeholder link).",
                    sort_order=1,
                    is_active=True,
                )
            )
        created += 1
    return created


def seed_awards_data(db: Session) -> dict[str, int]:
    """Seed starter awards, categories/tracks, honorary doctorate, and placeholder winners."""
    if db.scalar(select(Award).limit(1)) is not None:
        return {"awards_created": 0, "winners_created": 0}
    specs = [
        {
            "slug": "curevita-research-excellence-awards-2027",
            "title": "Curevita Research Excellence Awards 2027",
            "year": 2027,
            "award_type": "research",
            "summary": "Recognizing breakthrough publications, innovation, and young scientists.",
            "eligibility_html": (
                "<p>Open to researchers, faculty, doctoral scholars, and institutions with "
                "verifiable contributions in the last 3 years.</p>"
            ),
            "guidelines_html": (
                "<p>Upload a consolidated CV/dossier PDF highlighting publications, patents, "
                "and community impact.</p>"
            ),
            "fee_amount": Decimal("1500.00"),
            "fee_currency": "INR",
            "fee_note": "Informational nomination fee — collected offline after verification.",
            "nomination_deadline": date(2027, 4, 30),
            "status": "open",
            "is_featured": True,
            "categories": [
                ("Best Young Researcher", "Life Sciences", "Early-career scientists under 40."),
                ("Innovation in BioData", "AI & Bioinformatics", "Data-driven tools & models."),
            ],
        },
        {
            "slug": "institutional-innovation-award-2027",
            "title": "Institutional Academic & Innovation Award 2027",
            "year": 2027,
            "award_type": "institutional",
            "summary": "Celebrating universities, labs, and hospitals advancing research culture.",
            "eligibility_html": "<p>Open to accredited colleges, universities, and hospitals.</p>",
            "guidelines_html": "<p>Provide institutional profile and collaboration metrics.</p>",
            "fee_amount": Decimal("3500.00"),
            "fee_currency": "INR",
            "fee_note": "Informational institutional fee — settled offline.",
            "nomination_deadline": date(2027, 5, 15),
            "status": "open",
            "is_featured": False,
            "categories": [
                ("Research Infrastructure Excellence", "Institutional", "Labs & centers."),
            ],
        },
        {
            "slug": "honorary-doctorate-2027",
            "title": "Honorary Doctorate Recognition 2027",
            "year": 2027,
            "award_type": "honorary_doctorate",
            "summary": "Distinguished recognition for lifelong leadership in science & education.",
            "eligibility_html": (
                "<p>Senior leaders, educators, and innovators with 15+ years of impact.</p>"
            ),
            "guidelines_html": "<p>Submit full biography, citation summary, and endorsements.</p>",
            "fee_amount": None,
            "fee_currency": "INR",
            "fee_note": "Evaluation & convocation fees shared offline after committee review.",
            "nomination_deadline": date(2027, 6, 30),
            "status": "open",
            "is_featured": True,
            "categories": [
                ("Lifetime Scientific Leadership", "Multidisciplinary", "Honorary recognition."),
            ],
        },
    ]
    created_awards = 0
    first_award = None
    first_cat = None
    for spec in specs:
        cats = spec.pop("categories")
        aw = Award(**spec)
        db.add(aw)
        db.flush()
        if first_award is None:
            first_award = aw
        for idx, (name, track, desc) in enumerate(cats, 1):
            c = AwardCategory(
                award_id=aw.id, name=name, subject_track=track, description=desc, sort_order=idx
            )
            db.add(c)
            db.flush()
            if first_cat is None:
                first_cat = c
        created_awards += 1

    winners_created = 0
    if first_award is not None:
        sample_winners = [
            (
                2026,
                "Dr. Sample Awardee One",
                "Placeholder University of Health Sciences",
                "Recognized for translational bioanalytical research (placeholder entry).",
            ),
            (
                2025,
                "Placeholder Research Institute",
                "India",
                "Recognized for academic collaboration excellence (placeholder entry).",
            ),
        ]
        for yr, wname, affil, cit in sample_winners:
            db.add(
                AwardWinner(
                    award_id=first_award.id,
                    category_id=first_cat.id if first_cat else None,
                    year=yr,
                    winner_name=wname,
                    affiliation=affil,
                    citation=cit,
                    is_published=True,
                    published_at=datetime(yr, 12, 1, tzinfo=UTC),
                )
            )
            winners_created += 1
    return {"awards_created": created_awards, "winners_created": winners_created}


def seed_help_data(db: Session) -> dict[str, int]:
    """Seed idempotent CurevitaHelp opportunities, institutions, and membership plans."""
    opps_created = 0
    if db.scalar(select(Opportunity.id).limit(1)) is None:
        opportunities = [
            Opportunity(
                opportunity_type="job",
                slug="research-associate-bioanalytics",
                title="Research Associate – Bioanalytics",
                organization="Curevita Research Partner Lab",
                location="Hyderabad",
                closing_date=date(2027, 3, 31),
                summary="Support LC-MS/MS bioanalytical method development and validation.",
                details_html=(
                    "<p>Hands-on experience with HPLC/LC-MS workflows and GLP documentation.</p>"
                ),
                apply_url="https://example.org/careers/research-associate",
                is_featured=True,
                status="active",
            ),
            Opportunity(
                opportunity_type="research",
                slug="translational-pharmacology-fellowship",
                title="Translational Pharmacology Research Fellowship",
                organization="National Health Sciences Centre",
                location="Bengaluru",
                closing_date=date(2027, 4, 30),
                summary="12-month fellowship focused on preclinical biomarker screening.",
                details_html="<p>Open to M.Pharm, M.Sc, and PhD scholars in life sciences.</p>",
                apply_url="https://example.org/fellowships/pharmacology",
                is_featured=True,
                status="active",
            ),
            Opportunity(
                opportunity_type="internship",
                slug="clinical-data-summer-internship",
                title="Clinical Data Management Summer Internship",
                organization="LifeSci Clinical Partners",
                location="Pune",
                closing_date=date(2027, 5, 15),
                summary="Eight-week guided internship in EDC systems and protocol monitoring.",
                details_html="<p>Certificate provided on successful project completion.</p>",
                apply_url="https://example.org/internships/cdm",
                is_featured=False,
                status="active",
            ),
        ]
        db.add_all(opportunities)
        db.flush()
        opps_created = len(opportunities)

    institutions_created = 0
    if db.scalar(select(Institution.id).limit(1)) is None:
        institutions = [
            Institution(
                slug="placeholder-institute-of-pharmaceutical-sciences",
                name="Placeholder Institute of Pharmaceutical Sciences",
                institution_type="university",
                state="Telangana",
                city="Hyderabad",
                website_url="https://example.edu/pharma",
                contact_email="info@example.edu",
                description=(
                    "Academic partner focusing on pharmaceutics, formulation R&D, "
                    "and clinical training (placeholder directory entry)."
                ),
                status="approved",
            ),
            Institution(
                slug="placeholder-centre-for-translational-biology",
                name="Placeholder Centre for Translational Biology",
                institution_type="research_institute",
                state="Karnataka",
                city="Bengaluru",
                website_url="https://example.org/ctb",
                contact_email="contact@example.org",
                description=(
                    "Multidisciplinary life-science research centre supporting genomics "
                    "and biomarker validation (placeholder directory entry)."
                ),
                status="approved",
            ),
        ]
        db.add_all(institutions)
        db.flush()
        institutions_created = len(institutions)

    plans_created = 0
    if db.scalar(select(MembershipPlan.id).limit(1)) is None:
        plans = [
            MembershipPlan(
                slug="institutional-directory-plus",
                name="Institutional Directory Plus",
                tagline="Enhanced profile placement for colleges, hospitals, and labs",
                price_amount=Decimal("12000.00"),
                currency="INR",
                duration_text="1 Year",
                benefits_json=[
                    "Featured placement in the CurevitaHelp Institutional Directory",
                    "Logo, brochure link, and verified contact showcase",
                    "Quarterly update support from our editorial desk",
                ],
                is_featured=False,
                is_active=True,
                sort_order=1,
            ),
            MembershipPlan(
                slug="campus-recruitment-promo",
                name="Campus & Opportunity Spotlight",
                tagline="Promote job openings, PhD admissions, and internships",
                price_amount=Decimal("25000.00"),
                currency="INR",
                duration_text="6 Months",
                benefits_json=[
                    "Up to 10 featured job, fellowship, or internship listings",
                    "Newsletter spotlight inclusion (subject to schedule)",
                    "Dedicated enquiry routing and manual invoice tracking",
                ],
                is_featured=True,
                is_active=True,
                sort_order=2,
            ),
            MembershipPlan(
                slug="annual-partner-showcase",
                name="Annual Partner Showcase",
                tagline="Full-year visibility across CurevitaHelp and partner announcements",
                price_amount=None,
                currency="INR",
                duration_text="Annual / Custom",
                benefits_json=[
                    "Custom banner and promotional campaign planning",
                    "Unlimited standard opportunity listings during term",
                    "Priority onboarding for MoU and academic collaborators",
                ],
                is_featured=False,
                is_active=True,
                sort_order=3,
            ),
        ]
        db.add_all(plans)
        db.flush()
        plans_created = len(plans)

    return {
        "help_opportunities_created": opps_created,
        "help_institutions_created": institutions_created,
        "help_plans_created": plans_created,
    }


def seed_shop_data(db: Session) -> dict[str, int]:
    """Seed idempotent Curevita Shop categories and sample catalog products."""
    categories_created = 0
    if db.scalar(select(ProductCategory.id).limit(1)) is None:
        cat_specs = [
            ProductCategory(
                slug="research-kits",
                name="Research Kits & Consumables",
                description="Essential bench tools, lab notebooks, and preparation kits.",
                sort_order=1,
                is_active=True,
            ),
            ProductCategory(
                slug="academic-books",
                name="Academic Books & Guides",
                description="Printed handbooks, monographs, and reference editions.",
                sort_order=2,
                is_active=True,
            ),
            ProductCategory(
                slug="wellness-resources",
                name="Wellness & Digital Aids",
                description="Evidence-informed guides, planners, and digital templates.",
                sort_order=3,
                is_active=True,
            ),
        ]
        db.add_all(cat_specs)
        db.flush()
        categories_created = len(cat_specs)

    cat_map = {c.slug: c.id for c in db.scalars(select(ProductCategory)).all()}

    products_created = 0
    if db.scalar(select(Product.id).limit(1)) is None:
        prod_specs = [
            Product(
                category_id=cat_map.get("research-kits"),
                slug="glp-lab-record-notebook",
                title="GLP Hardbound Laboratory Notebook",
                description=(
                    "Numbered, acid-free archival laboratory record book designed for "
                    "reproducible research documentation and audit readiness."
                ),
                price_display="INR 850",
                marketplace_links_json=[
                    {"label": "Amazon", "url": "https://example.org/shop/glp-notebook-amazon"},
                    {"label": "Flipkart", "url": "https://example.org/shop/glp-notebook-flipkart"},
                ],
                is_featured=True,
                is_active=True,
            ),
            Product(
                category_id=cat_map.get("research-kits"),
                slug="pipette-calibration-log-kit",
                title="Pipette Calibration Log & Tag Kit",
                description=(
                    "Waterproof calibration labels, checklist cards, and SOP quick-reference "
                    "sheets for analytical and microbiology laboratories."
                ),
                price_display="INR 1,200",
                marketplace_links_json=[
                    {"label": "Partner Store", "url": "https://example.org/shop/pipette-kit"},
                ],
                is_featured=False,
                is_active=True,
            ),
            Product(
                category_id=cat_map.get("academic-books"),
                slug="research-methodology-handbook",
                title="Applied Research Methodology Handbook",
                description=(
                    "Practical guide covering study design, biostatistics fundamentals, "
                    "ethics approval workflows, and manuscript preparation."
                ),
                price_display="INR 1,499",
                marketplace_links_json=[
                    {"label": "Amazon", "url": "https://example.org/shop/methodology-handbook"},
                ],
                is_featured=True,
                is_active=True,
            ),
            Product(
                category_id=cat_map.get("wellness-resources"),
                slug="academic-wellbeing-planner",
                title="Researcher Wellbeing & Routine Planner",
                description=(
                    "Structured 90-day daily planner supporting deep work, posture breaks, "
                    "sleep hygiene, and balanced research productivity."
                ),
                price_display="INR 599",
                marketplace_links_json=[
                    {"label": "Partner Store", "url": "https://example.org/shop/wellbeing-planner"},
                ],
                is_featured=True,
                is_active=True,
            ),
        ]
        db.add_all(prod_specs)
        db.flush()
        products_created = len(prod_specs)

    return {
        "shop_categories_created": categories_created,
        "shop_products_created": products_created,
    }


def seed_incubator_data(db: Session) -> dict[str, int]:
    """Seed idempotent CBAT-TBI mentors and public placeholder portfolio startups."""
    mentors_created = 0
    if db.scalar(select(Mentor.id).limit(1)) is None:
        mentors = [
            Mentor(
                full_name="Dr. Sample Mentor One",
                expertise="Biologics Scale-Up & GMP Strategy",
                vertical="biotech_therapeutics",
                affiliation="Placeholder Biopharma Advisory",
                bio="Supports translational biotherapeutics teams on IND readiness.",
                is_active=True,
            ),
            Mentor(
                full_name="Dr. Sample Mentor Two",
                expertise="Point-of-Care Diagnostics & Regulatory",
                vertical="diagnostics_medtech",
                affiliation="Placeholder MedTech Consortium",
                bio="Advises on IVD validation, ISO 13485, and clinical pilot protocols.",
                is_active=True,
            ),
            Mentor(
                full_name="Prof. Sample Mentor Three",
                expertise="IP Filing & Technology Commercialization",
                vertical="pharmaceuticals_formulation",
                affiliation="Placeholder Academic Innovation Cell",
                bio="Guides patent drafting, licensing strategy, and industry MoUs.",
                is_active=True,
            ),
        ]
        db.add_all(mentors)
        db.flush()
        mentors_created = len(mentors)

    startups_created = 0
    if db.scalar(select(Startup.id).limit(1)) is None:
        s1 = Startup(
            slug="placeholder-novabio-diagnostics",
            name="Placeholder NovaBio Diagnostics",
            vertical="diagnostics_medtech",
            stage="core_incubation",
            summary=(
                "Rapid paper-based lateral flow diagnostics for community screening "
                "(placeholder portfolio entry)."
            ),
            website_url="https://example.org/novabio",
            status="active",
            is_public=True,
        )
        s2 = Startup(
            slug="placeholder-ayurwell-therapeutics",
            name="Placeholder AyurWell Therapeutics",
            vertical="nutraceuticals_ayurveda",
            stage="scale_up",
            summary=(
                "Standardized herbal formulation platform backed by analytical QC "
                "(placeholder portfolio entry)."
            ),
            website_url="https://example.org/ayurwell",
            status="graduated",
            is_public=True,
        )
        db.add_all([s1, s2])
        db.flush()
        db.add_all(
            [
                Founder(
                    startup_id=s1.id,
                    full_name="Dr. Placeholder Founder A",
                    role_title="Co-Founder & CEO",
                ),
                Founder(
                    startup_id=s2.id,
                    full_name="Ms. Placeholder Founder B",
                    role_title="Founder",
                ),
            ]
        )
        proj = IncubatorProject(
            startup_id=s1.id,
            title="Portable Dengue Assay Validation",
            summary="Field sensitivity validation across 200 clinical samples.",
            ip_status="Provisional Filed",
            funding_info="Sample Seed Grant (INR 15 Lakhs)",
            commercialization_stage="Clinical Pilot",
            status="active",
        )
        db.add(proj)
        db.flush()
        first_mentor = db.scalar(
            select(Mentor).where(Mentor.vertical == "diagnostics_medtech").limit(1)
        )
        if first_mentor is not None:
            db.add(MentorAssignment(project_id=proj.id, mentor_id=first_mentor.id))
        db.add(
            Milestone(
                project_id=proj.id,
                title="Complete Lab Bench Sensitivity Study",
                due_date=date(2027, 4, 30),
                progress_pct=60,
                status="in_progress",
                notes="Initial 120 samples completed.",
            )
        )
        startups_created = 2

    return {
        "incubator_mentors_created": mentors_created,
        "incubator_startups_created": startups_created,
    }


def run_seed(
    db: Session,
    admin_email: str | None = None,
    admin_password: str | None = None,
    admin_name: str | None = None,
) -> dict[str, object]:
    """Run all idempotent seed steps inside a single transaction."""
    role_map = seed_roles_and_permissions(db)
    settings_created = seed_site_settings(db)
    journals_created = seed_journal_references(db)
    templates_created = seed_email_templates(db)
    cms_summary = seed_cms_foundation(db)
    sample_summary = seed_cms_sample_content(db)
    lab_services_created = seed_lab_services(db)
    edu_summary = seed_education_data(db)
    pub_summary = seed_publishing_data(db)
    events_created = seed_events_data(db)
    awards_summary = seed_awards_data(db)
    help_summary = seed_help_data(db)
    shop_summary = seed_shop_data(db)
    incubator_summary = seed_incubator_data(db)
    forms_created = seed_application_forms(db)
    admin_created = seed_default_admin(
        db,
        role_map,
        admin_email=admin_email,
        admin_password=admin_password,
        admin_name=admin_name,
    )
    db.commit()
    return {
        "roles": len(role_map),
        "settings_created": settings_created,
        "journals_created": journals_created,
        "email_templates_created": templates_created,
        "lab_services_created": lab_services_created,
        "events_created": events_created,
        "application_forms_created": forms_created,
        **edu_summary,
        **pub_summary,
        **awards_summary,
        **help_summary,
        **shop_summary,
        **incubator_summary,
        **cms_summary,
        "sample_content": sample_summary,
        "admin_created": admin_created,
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    with SessionLocal() as db:
        summary = run_seed(db)
    logger.info("Seed complete: %s", summary)


if __name__ == "__main__":
    main()
