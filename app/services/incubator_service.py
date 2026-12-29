"""Business logic for Technology Business Incubator (CBAT-TBI: P16, P98–P106, ADM20)."""

import re
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.models.identity import User
from app.models.incubator import (
    Founder,
    IncubatorProject,
    Mentor,
    MentorAssignment,
    Milestone,
    Startup,
)
from app.services.admin_crud import apply_search
from app.services.audit_service import AuditService

INCUBATOR_VERTICALS: list[dict[str, str]] = [
    {
        "key": "biotech_therapeutics",
        "name": "Biotech & Therapeutics",
        "icon": "bi-capsule",
        "summary": "Biologics, cell-free therapeutics, vaccines, and novel drug discovery.",
    },
    {
        "key": "diagnostics_medtech",
        "name": "Diagnostics & MedTech",
        "icon": "bi-activity",
        "summary": "Point-of-care devices, biosensors, imaging kits, and clinical diagnostics.",
    },
    {
        "key": "digital_health_ai",
        "name": "Digital Health & AI",
        "icon": "bi-cpu",
        "summary": "Clinical decision support, bioinformatics pipelines, and telehealth tools.",
    },
    {
        "key": "pharmaceuticals_formulation",
        "name": "Pharmaceuticals & Formulation",
        "icon": "bi-droplet-half",
        "summary": "Novel drug delivery systems, nano-formulations, and analytical QC innovations.",
    },
    {
        "key": "nutraceuticals_ayurveda",
        "name": "Nutraceuticals & Ayurveda",
        "icon": "bi-flower1",
        "summary": "Evidence-based herbal extracts, functional foods, and integrative wellness.",
    },
    {
        "key": "sustainable_bioeconomy",
        "name": "Sustainable Bioeconomy",
        "icon": "bi-recycle",
        "summary": "Bio-materials, fermentation technologies, and green laboratory processes.",
    },
]

VALID_VERTICALS: tuple[str, ...] = tuple(v["key"] for v in INCUBATOR_VERTICALS)
VERTICAL_MAP: dict[str, dict[str, str]] = {v["key"]: v for v in INCUBATOR_VERTICALS}

INCUBATOR_STAGES: dict[str, dict[str, Any]] = {
    "pre_incubation": {
        "key": "pre_incubation",
        "track": "Ignite Track",
        "title": "Pre-Incubation (P100)",
        "duration": "3–6 Months",
        "summary": (
            "Ideation to proof-of-concept support for faculty innovators, "
            "PhD scholars, and early-stage founders."
        ),
        "offerings": [
            "Problem validation and market-fit discovery clinics",
            "Literature, patent landscape, and prior-art guidance",
            "Access to shared orientation seminars and mentor office hours",
            "Pitch deck preparation and grant-readiness coaching",
        ],
        "eligibility": "Individual innovators, student teams, and pre-registered ventures.",
    },
    "core_incubation": {
        "key": "core_incubation",
        "track": "Build & Validate Track",
        "title": "Core Incubation (P101)",
        "duration": "12–18 Months",
        "summary": (
            "Hands-on technical validation, prototyping, regulatory planning, "
            "and IP filing for registered deep-tech startups."
        ),
        "offerings": [
            "Dedicated mentor pairing across scientific and business tracks",
            "Laboratory collaboration access and pilot study planning",
            "IP/patent strategy and provisional filing advisory",
            "Quarterly milestone reviews and funding-readiness tracking",
        ],
        "eligibility": "Registered startups with an initial prototype or validated research data.",
    },
    "scale_up": {
        "key": "scale_up",
        "track": "Commercialization Track",
        "title": "Scale-Up & Commercialization (P102)",
        "duration": "12–24 Months",
        "summary": (
            "Go-to-market execution, industry partnerships, compliance, "
            "and technology transfer for growth-ready ventures."
        ),
        "offerings": [
            "Industry, hospital, and academic MoU introductions",
            "Commercialization roadmap and licensing advisory",
            "Investor demo days and strategic partnership showcases",
            "Compliance, GMP/GLP documentation, and quality system readiness",
        ],
        "eligibility": "Revenue-ready or pilot-validated startups scaling to market deployment.",
    },
}

VALID_STAGES: tuple[str, ...] = ("pre_incubation", "core_incubation", "scale_up")
VALID_STARTUP_STATUSES: tuple[str, ...] = ("applied", "active", "graduated", "rejected")
VALID_PROJECT_STATUSES: tuple[str, ...] = ("submitted", "active", "completed", "on_hold")
VALID_MILESTONE_STATUSES: tuple[str, ...] = ("pending", "in_progress", "completed")

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str, fallback: str = "startup") -> str:
    return _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")[:170] or fallback


def _safe_http_url(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
        raise BadRequestError("URL must start with https:// or http://.")
    return cleaned[:500]


def _parse_date(raw: str | date | None) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise BadRequestError("Invalid date format (expected YYYY-MM-DD).") from exc


class IncubatorService:
    """Manages CBAT-TBI portfolio, mentors, startup applications, projects & milestones."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    def _is_staff(self, user: User) -> bool:
        return user.has_role("super_admin") or "cms.manage" in user.permission_codes

    # --- Public Directory ---
    def list_public_startups(
        self, *, vertical: str = "", stage: str = "", q: str = ""
    ) -> list[Startup]:
        stmt = (
            select(Startup)
            .options(selectinload(Startup.founders))
            .where(
                Startup.deleted_at.is_(None),
                Startup.is_public.is_(True),
                Startup.status.in_(("active", "graduated")),
            )
        )
        if vertical in VALID_VERTICALS:
            stmt = stmt.where(Startup.vertical == vertical)
        if stage in VALID_STAGES:
            stmt = stmt.where(Startup.stage == stage)
        stmt = apply_search(stmt, q, (Startup.name, Startup.summary))
        stmt = stmt.order_by(Startup.status.asc(), Startup.name.asc())
        return list(self.db.scalars(stmt).all())

    def list_mentors(self, *, vertical: str = "", active_only: bool = True) -> list[Mentor]:
        stmt = select(Mentor)
        if active_only:
            stmt = stmt.where(Mentor.is_active.is_(True))
        if vertical in VALID_VERTICALS:
            stmt = stmt.where(Mentor.vertical == vertical)
        stmt = stmt.order_by(Mentor.full_name.asc())
        return list(self.db.scalars(stmt).all())

    # --- User / Founder Operations ---
    def apply_startup(
        self,
        user: User,
        *,
        name: str,
        vertical: str,
        stage: str = "pre_incubation",
        summary: str = "",
        website_url: str = "",
        founders: list[dict[str, str]] | None = None,
    ) -> Startup:
        clean_name = (name or "").strip()
        if len(clean_name) < 2:
            raise BadRequestError("Startup name must be at least 2 characters.")
        if vertical not in VALID_VERTICALS:
            raise BadRequestError("Please select a valid incubator vertical.")
        clean_stage = stage if stage in VALID_STAGES else "pre_incubation"
        safe_url = _safe_http_url(website_url)

        base_slug = _slugify(clean_name, fallback="startup")
        slug = base_slug
        suffix = 1
        while self.db.scalar(select(Startup).where(Startup.slug == slug)) is not None:
            suffix += 1
            slug = f"{base_slug}-{suffix}"

        startup = Startup(
            slug=slug,
            name=clean_name[:220],
            vertical=vertical,
            stage=clean_stage,
            summary=(summary or "").strip(),
            website_url=safe_url,
            user_id=user.id,
            status="applied",
            is_public=False,
        )
        self.db.add(startup)
        self.db.flush()

        for f in founders or []:
            fname = (f.get("full_name") or "").strip()
            if not fname:
                continue
            self.db.add(
                Founder(
                    startup_id=startup.id,
                    full_name=fname[:150],
                    role_title=(f.get("role_title") or "").strip()[:120],
                    email=(f.get("email") or "").strip()[:255],
                    linkedin_url=_safe_http_url(f.get("linkedin_url") or ""),
                    bio=(f.get("bio") or "").strip(),
                )
            )

        self.audit.record(
            action="incubator.startup.apply",
            actor=user,
            entity_type="startup",
            entity_id=startup.id,
            change_summary={"slug": startup.slug, "vertical": startup.vertical},
            commit=False,
        )
        self.db.commit()
        return self.get_startup_by_id(startup.id)

    def get_startup_by_id(self, startup_id: int) -> Startup:
        row = self.db.scalar(
            select(Startup)
            .options(
                selectinload(Startup.founders),
                selectinload(Startup.projects).selectinload(IncubatorProject.milestones),
                selectinload(Startup.projects)
                .selectinload(IncubatorProject.mentor_assignments)
                .selectinload(MentorAssignment.mentor),
            )
            .where(Startup.id == startup_id, Startup.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Startup not found.")
        return row

    def list_user_startups(self, user: User) -> list[Startup]:
        stmt = (
            select(Startup)
            .options(
                selectinload(Startup.founders),
                selectinload(Startup.projects).selectinload(IncubatorProject.milestones),
                selectinload(Startup.projects)
                .selectinload(IncubatorProject.mentor_assignments)
                .selectinload(MentorAssignment.mentor),
            )
            .where(Startup.user_id == user.id, Startup.deleted_at.is_(None))
            .order_by(Startup.created_at.desc(), Startup.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def submit_project(
        self,
        user: User,
        *,
        startup_id: int,
        title: str,
        summary: str = "",
        ip_status: str = "Pending Assessment",
        funding_info: str = "",
        commercialization_stage: str = "Concept / Lab Validation",
    ) -> IncubatorProject:
        startup = self.get_startup_by_id(startup_id)
        if startup.user_id != user.id and not self._is_staff(user):
            raise ForbiddenError("You can only submit projects for your own startup.")
        clean_title = (title or "").strip()
        if len(clean_title) < 3:
            raise BadRequestError("Project title must be at least 3 characters.")

        proj = IncubatorProject(
            startup_id=startup.id,
            title=clean_title[:220],
            summary=(summary or "").strip(),
            ip_status=(ip_status or "Pending Assessment").strip()[:120],
            funding_info=(funding_info or "").strip(),
            commercialization_stage=(
                (commercialization_stage or "Concept / Lab Validation").strip()[:120]
            ),
            status="submitted",
        )
        self.db.add(proj)
        self.db.flush()
        self.audit.record(
            action="incubator.project.submit",
            actor=user,
            entity_type="incubator_project",
            entity_id=proj.id,
            change_summary={"startup_id": startup.id, "title": proj.title},
            commit=False,
        )
        self.db.commit()
        return self.get_project(proj.id, actor=user)

    def get_project(self, project_id: int, *, actor: User | None = None) -> IncubatorProject:
        row = self.db.scalar(
            select(IncubatorProject)
            .options(
                selectinload(IncubatorProject.startup),
                selectinload(IncubatorProject.milestones),
                selectinload(IncubatorProject.mentor_assignments).selectinload(
                    MentorAssignment.mentor
                ),
            )
            .where(IncubatorProject.id == project_id, IncubatorProject.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Incubator project not found.")
        if actor is not None and row.startup.user_id != actor.id and not self._is_staff(actor):
            raise ForbiddenError("You do not have access to this project.")
        return row

    def update_milestone_progress(
        self,
        actor: User,
        *,
        project_id: int,
        milestone_id: int,
        progress_pct: int,
        status: str | None = None,
        notes: str | None = None,
    ) -> Milestone:
        proj = self.get_project(project_id, actor=actor)
        ms = self.db.scalar(
            select(Milestone).where(Milestone.id == milestone_id, Milestone.project_id == proj.id)
        )
        if ms is None:
            raise NotFoundError("Milestone not found.")
        pct = max(0, min(100, int(progress_pct)))
        ms.progress_pct = pct
        if status and status in VALID_MILESTONE_STATUSES:
            ms.status = status
        elif pct >= 100:
            ms.status = "completed"
        elif pct > 0:
            ms.status = "in_progress"
        else:
            ms.status = "pending"
        if notes is not None:
            ms.notes = notes.strip()
        self.audit.record(
            action="incubator.milestone.update",
            actor=actor,
            entity_type="milestone",
            entity_id=ms.id,
            change_summary={"progress_pct": ms.progress_pct, "status": ms.status},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(ms)
        return ms

    # --- Admin Operations ---
    def list_all_startups(
        self, *, vertical: str = "", stage: str = "", status: str = "", q: str = ""
    ) -> list[Startup]:
        stmt = (
            select(Startup)
            .options(selectinload(Startup.founders), selectinload(Startup.projects))
            .where(Startup.deleted_at.is_(None))
        )
        if vertical in VALID_VERTICALS:
            stmt = stmt.where(Startup.vertical == vertical)
        if stage in VALID_STAGES:
            stmt = stmt.where(Startup.stage == stage)
        if status in VALID_STARTUP_STATUSES:
            stmt = stmt.where(Startup.status == status)
        stmt = apply_search(stmt, q, (Startup.name, Startup.summary))
        stmt = stmt.order_by(Startup.created_at.desc(), Startup.id.desc())
        return list(self.db.scalars(stmt).all())

    def update_startup_admin(
        self,
        actor: User,
        *,
        startup_id: int,
        status: str,
        stage: str,
        is_public: bool,
    ) -> Startup:
        startup = self.get_startup_by_id(startup_id)
        if status not in VALID_STARTUP_STATUSES:
            raise BadRequestError("Invalid startup status.")
        if stage not in VALID_STAGES:
            raise BadRequestError("Invalid startup stage.")
        startup.status = status
        startup.stage = stage
        startup.is_public = is_public
        self.audit.record(
            action="admin.startup.update",
            actor=actor,
            entity_type="startup",
            entity_id=startup.id,
            change_summary={
                "status": startup.status,
                "stage": startup.stage,
                "is_public": startup.is_public,
            },
            commit=False,
        )
        self.db.commit()
        return self.get_startup_by_id(startup.id)

    def delete_startup(self, actor: User, startup_id: int) -> None:
        startup = self.get_startup_by_id(startup_id)
        startup.soft_delete()
        self.audit.record(
            action="admin.startup.delete",
            actor=actor,
            entity_type="startup",
            entity_id=startup.id,
            change_summary={"slug": startup.slug},
            commit=False,
        )
        self.db.commit()

    def save_mentor(
        self,
        actor: User,
        *,
        mentor_id: int | None = None,
        full_name: str,
        expertise: str = "",
        vertical: str = "",
        affiliation: str = "",
        bio: str = "",
        is_active: bool = True,
    ) -> Mentor:
        clean_name = (full_name or "").strip()
        if len(clean_name) < 2:
            raise BadRequestError("Mentor name must be at least 2 characters.")
        clean_vertical = vertical if vertical in VALID_VERTICALS else ""
        if mentor_id is None:
            row = Mentor(
                full_name=clean_name[:150],
                expertise=(expertise or "").strip()[:220],
                vertical=clean_vertical,
                affiliation=(affiliation or "").strip()[:220],
                bio=(bio or "").strip(),
                is_active=is_active,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.mentor.create"
        else:
            row = self.db.scalar(select(Mentor).where(Mentor.id == mentor_id))
            if row is None:
                raise NotFoundError("Mentor not found.")
            row.full_name = clean_name[:150]
            row.expertise = (expertise or "").strip()[:220]
            row.vertical = clean_vertical
            row.affiliation = (affiliation or "").strip()[:220]
            row.bio = (bio or "").strip()
            row.is_active = is_active
            action = "admin.mentor.update"
        self.audit.record(
            action=action,
            actor=actor,
            entity_type="mentor",
            entity_id=row.id,
            change_summary={"full_name": row.full_name, "is_active": row.is_active},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_mentor(self, actor: User, mentor_id: int) -> None:
        row = self.db.scalar(select(Mentor).where(Mentor.id == mentor_id))
        if row is None:
            raise NotFoundError("Mentor not found.")
        self.audit.record(
            action="admin.mentor.delete",
            actor=actor,
            entity_type="mentor",
            entity_id=row.id,
            change_summary={"full_name": row.full_name},
            commit=False,
        )
        self.db.delete(row)
        self.db.commit()

    def list_all_projects(self, *, status: str = "") -> list[IncubatorProject]:
        stmt = (
            select(IncubatorProject)
            .options(
                selectinload(IncubatorProject.startup),
                selectinload(IncubatorProject.milestones),
                selectinload(IncubatorProject.mentor_assignments).selectinload(
                    MentorAssignment.mentor
                ),
            )
            .where(IncubatorProject.deleted_at.is_(None))
        )
        if status in VALID_PROJECT_STATUSES:
            stmt = stmt.where(IncubatorProject.status == status)
        stmt = stmt.order_by(IncubatorProject.created_at.desc(), IncubatorProject.id.desc())
        return list(self.db.scalars(stmt).all())

    def update_project_tracking(
        self,
        actor: User,
        *,
        project_id: int,
        ip_status: str,
        funding_info: str,
        commercialization_stage: str,
        status: str,
    ) -> IncubatorProject:
        proj = self.get_project(project_id)
        if status not in VALID_PROJECT_STATUSES:
            raise BadRequestError("Invalid project status.")
        proj.ip_status = (ip_status or "").strip()[:120]
        proj.funding_info = (funding_info or "").strip()
        proj.commercialization_stage = (commercialization_stage or "").strip()[:120]
        proj.status = status
        self.audit.record(
            action="admin.incubator_project.update",
            actor=actor,
            entity_type="incubator_project",
            entity_id=proj.id,
            change_summary={"status": proj.status, "ip_status": proj.ip_status},
            commit=False,
        )
        self.db.commit()
        return self.get_project(proj.id)

    def assign_mentor(self, actor: User, project_id: int, mentor_id: int) -> None:
        proj = self.get_project(project_id)
        mentor = self.db.scalar(select(Mentor).where(Mentor.id == mentor_id))
        if mentor is None:
            raise NotFoundError("Mentor not found.")
        exists = self.db.scalar(
            select(MentorAssignment).where(
                MentorAssignment.project_id == proj.id,
                MentorAssignment.mentor_id == mentor.id,
            )
        )
        if exists is not None:
            return
        self.db.add(MentorAssignment(project_id=proj.id, mentor_id=mentor.id))
        self.audit.record(
            action="admin.mentor.assign",
            actor=actor,
            entity_type="incubator_project",
            entity_id=proj.id,
            change_summary={"mentor_id": mentor.id, "mentor_name": mentor.full_name},
            commit=False,
        )
        self.db.commit()

    def remove_mentor_assignment(self, actor: User, project_id: int, mentor_id: int) -> None:
        link = self.db.scalar(
            select(MentorAssignment).where(
                MentorAssignment.project_id == project_id,
                MentorAssignment.mentor_id == mentor_id,
            )
        )
        if link is None:
            return
        self.db.delete(link)
        self.audit.record(
            action="admin.mentor.unassign",
            actor=actor,
            entity_type="incubator_project",
            entity_id=project_id,
            change_summary={"mentor_id": mentor_id},
            commit=False,
        )
        self.db.commit()

    def add_milestone(
        self,
        actor: User,
        *,
        project_id: int,
        title: str,
        due_date: str | date | None = None,
        notes: str = "",
    ) -> Milestone:
        proj = self.get_project(project_id)
        clean_title = (title or "").strip()
        if len(clean_title) < 2:
            raise BadRequestError("Milestone title is required.")
        ms = Milestone(
            project_id=proj.id,
            title=clean_title[:200],
            due_date=_parse_date(due_date),
            progress_pct=0,
            status="pending",
            notes=(notes or "").strip(),
        )
        self.db.add(ms)
        self.db.flush()
        self.audit.record(
            action="admin.milestone.create",
            actor=actor,
            entity_type="milestone",
            entity_id=ms.id,
            change_summary={"project_id": proj.id, "title": ms.title},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(ms)
        return ms

    def delete_milestone(self, actor: User, milestone_id: int) -> None:
        ms = self.db.scalar(select(Milestone).where(Milestone.id == milestone_id))
        if ms is None:
            raise NotFoundError("Milestone not found.")
        self.audit.record(
            action="admin.milestone.delete",
            actor=actor,
            entity_type="milestone",
            entity_id=ms.id,
            change_summary={"title": ms.title},
            commit=False,
        )
        self.db.delete(ms)
        self.db.commit()

    # --- Serializers ---
    @staticmethod
    def serialize_startup(s: Startup, *, include_projects: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": s.id,
            "slug": s.slug,
            "name": s.name,
            "vertical": s.vertical,
            "vertical_name": VERTICAL_MAP.get(s.vertical, {}).get("name", s.vertical),
            "stage": s.stage,
            "summary": s.summary,
            "website_url": s.website_url,
            "status": s.status,
            "is_public": s.is_public,
            "founders": [
                {
                    "id": f.id,
                    "full_name": f.full_name,
                    "role_title": f.role_title,
                    "linkedin_url": f.linkedin_url,
                }
                for f in (s.founders or [])
            ],
        }
        if include_projects:
            data["projects"] = [IncubatorService.serialize_project(p) for p in (s.projects or [])]
        return data

    @staticmethod
    def serialize_mentor(m: Mentor) -> dict[str, Any]:
        return {
            "id": m.id,
            "full_name": m.full_name,
            "expertise": m.expertise,
            "vertical": m.vertical,
            "vertical_name": VERTICAL_MAP.get(m.vertical, {}).get("name", m.vertical),
            "affiliation": m.affiliation,
            "bio": m.bio,
            "is_active": m.is_active,
        }

    @staticmethod
    def serialize_milestone(ms: Milestone) -> dict[str, Any]:
        return {
            "id": ms.id,
            "project_id": ms.project_id,
            "title": ms.title,
            "due_date": ms.due_date.isoformat() if ms.due_date else None,
            "progress_pct": ms.progress_pct,
            "status": ms.status,
            "notes": ms.notes,
        }

    @staticmethod
    def serialize_project(p: IncubatorProject) -> dict[str, Any]:
        return {
            "id": p.id,
            "startup_id": p.startup_id,
            "title": p.title,
            "summary": p.summary,
            "ip_status": p.ip_status,
            "funding_info": p.funding_info,
            "commercialization_stage": p.commercialization_stage,
            "status": p.status,
            "mentors": [
                IncubatorService.serialize_mentor(a.mentor)
                for a in (p.mentor_assignments or [])
                if a.mentor is not None
            ],
            "milestones": [IncubatorService.serialize_milestone(m) for m in (p.milestones or [])],
        }
