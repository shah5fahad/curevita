"""Business logic for CurevitaHelp (P11, P77–P83) & Admin management."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.sanitize import sanitize_html
from app.models.base import utcnow
from app.models.help import AdvertisementEnquiry, Institution, MembershipPlan, Opportunity
from app.models.identity import User
from app.services.admin_crud import (
    PaginatedResult,
    apply_search,
    change_status_with_audit,
    paginate_query,
)
from app.services.audit_service import AuditService

VALID_OPPORTUNITY_TYPES: tuple[str, ...] = (
    "job",
    "research",
    "fellowship",
    "internship",
    "walk_in",
    "phd_admission",
)
VALID_OPPORTUNITY_STATUSES: tuple[str, ...] = ("draft", "active", "expired")
VALID_INSTITUTION_TYPES: tuple[str, ...] = (
    "university",
    "college",
    "hospital",
    "laboratory",
    "research_institute",
    "industry",
)
VALID_INSTITUTION_STATUSES: tuple[str, ...] = ("pending", "approved", "rejected")
VALID_AD_ENQUIRY_STATUSES: tuple[str, ...] = ("new", "in_progress", "quoted", "resolved", "closed")

CAREER_TYPES: tuple[str, ...] = ("job", "walk_in")
RESEARCH_TYPES: tuple[str, ...] = ("research", "fellowship", "phd_admission")
INTERNSHIP_TYPES: tuple[str, ...] = ("internship",)

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_EMAIL_ADAPTER = TypeAdapter(EmailStr)


def _slugify(value: str, fallback: str = "item") -> str:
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


def _parse_price(raw: str | Decimal | float | None) -> Decimal | None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    try:
        val = Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise BadRequestError("Price must be a valid number.") from exc
    if val < 0:
        raise BadRequestError("Price cannot be negative.")
    return val.quantize(Decimal("0.01"))


def _validate_email(raw: str) -> str:
    cleaned = (raw or "").strip().lower()
    try:
        return str(_EMAIL_ADAPTER.validate_python(cleaned))
    except ValidationError as exc:
        raise BadRequestError("Please enter a valid email address.") from exc


def _parse_benefits(raw: str | list[str]) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return [line.strip() for line in (raw or "").splitlines() if line.strip()]


class CurevitaHelpService:
    """Provides public CurevitaHelp discovery, submissions, and admin management."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    # --- Opportunities (Public + Admin) ---
    def list_opportunities(
        self,
        *,
        types: tuple[str, ...] | None = None,
        opportunity_type: str = "",
        q: str = "",
        location: str = "",
        include_non_active: bool = False,
        status: str = "",
        page: int = 1,
        per_page: int = 20,
    ) -> PaginatedResult:
        stmt = select(Opportunity).where(Opportunity.deleted_at.is_(None))
        if not include_non_active:
            stmt = stmt.where(Opportunity.status == "active")
        elif status in VALID_OPPORTUNITY_STATUSES:
            stmt = stmt.where(Opportunity.status == status)
        if opportunity_type and opportunity_type in VALID_OPPORTUNITY_TYPES:
            stmt = stmt.where(Opportunity.opportunity_type == opportunity_type)
        elif types:
            stmt = stmt.where(Opportunity.opportunity_type.in_(types))
        if location and location.strip():
            stmt = stmt.where(Opportunity.location.ilike(f"%{location.strip()}%"))
        stmt = apply_search(
            stmt, q, (Opportunity.title, Opportunity.organization, Opportunity.summary)
        )
        stmt = stmt.order_by(
            Opportunity.is_featured.desc(),
            Opportunity.closing_date.asc().nulls_last(),
            Opportunity.id.desc(),
        )
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def get_opportunity_by_slug(self, slug: str, *, public_only: bool = True) -> Opportunity:
        stmt = select(Opportunity).where(
            Opportunity.slug == slug.strip().lower(), Opportunity.deleted_at.is_(None)
        )
        if public_only:
            stmt = stmt.where(Opportunity.status == "active")
        row = self.db.scalar(stmt)
        if row is None:
            raise NotFoundError("Opportunity not found.")
        return row

    def get_opportunity_by_id(self, opp_id: int) -> Opportunity:
        row = self.db.scalar(
            select(Opportunity).where(Opportunity.id == opp_id, Opportunity.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Opportunity not found.")
        return row

    def save_opportunity(
        self,
        actor: User,
        *,
        opp_id: int | None = None,
        opportunity_type: str,
        title: str,
        slug: str = "",
        organization: str = "",
        location: str = "",
        closing_date: str | date | None = None,
        summary: str = "",
        details_html: str = "",
        apply_url: str = "",
        is_featured: bool = False,
        status: str = "active",
    ) -> Opportunity:
        if opportunity_type not in VALID_OPPORTUNITY_TYPES:
            raise BadRequestError("Invalid opportunity type.")
        if status not in VALID_OPPORTUNITY_STATUSES:
            raise BadRequestError("Invalid opportunity status.")
        clean_title = (title or "").strip()
        if len(clean_title) < 3:
            raise BadRequestError("Opportunity title must be at least 3 characters.")
        clean_slug = _slugify(slug or clean_title, fallback="opportunity")
        safe_apply = _safe_http_url(apply_url)

        dup = select(Opportunity).where(Opportunity.slug == clean_slug)
        if opp_id is not None:
            dup = dup.where(Opportunity.id != opp_id)
        if self.db.scalar(dup) is not None:
            raise ConflictError(f"An opportunity with slug '{clean_slug}' already exists.")

        sanitized_html = sanitize_html(details_html or "")
        parsed_closing = _parse_date(closing_date)

        if opp_id is None:
            row = Opportunity(
                opportunity_type=opportunity_type,
                slug=clean_slug,
                title=clean_title[:220],
                organization=organization.strip()[:200],
                location=location.strip()[:150],
                closing_date=parsed_closing,
                summary=summary.strip(),
                details_html=sanitized_html,
                apply_url=safe_apply,
                is_featured=is_featured,
                status=status,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.help_opportunity.create"
        else:
            row = self.get_opportunity_by_id(opp_id)
            row.opportunity_type = opportunity_type
            row.slug = clean_slug
            row.title = clean_title[:220]
            row.organization = organization.strip()[:200]
            row.location = location.strip()[:150]
            row.closing_date = parsed_closing
            row.summary = summary.strip()
            row.details_html = sanitized_html
            row.apply_url = safe_apply
            row.is_featured = is_featured
            row.status = status
            action = "admin.help_opportunity.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="opportunity",
            entity_id=row.id,
            change_summary={"slug": row.slug, "status": row.status},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_opportunity(self, actor: User, opp_id: int) -> None:
        row = self.get_opportunity_by_id(opp_id)
        row.soft_delete()
        self.audit.record(
            action="admin.help_opportunity.delete",
            actor=actor,
            entity_type="opportunity",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    # --- Institutions (Public Directory + User Submission + Admin Review) ---
    def list_institutions(
        self,
        *,
        q: str = "",
        institution_type: str = "",
        state: str = "",
        include_non_approved: bool = False,
        status: str = "",
        page: int = 1,
        per_page: int = 20,
    ) -> PaginatedResult:
        stmt = select(Institution).where(Institution.deleted_at.is_(None))
        if not include_non_approved:
            stmt = stmt.where(Institution.status == "approved")
        elif status in VALID_INSTITUTION_STATUSES:
            stmt = stmt.where(Institution.status == status)
        if institution_type and institution_type.strip():
            stmt = stmt.where(Institution.institution_type == institution_type.strip())
        if state and state.strip():
            stmt = stmt.where(Institution.state.ilike(f"%{state.strip()}%"))
        stmt = apply_search(stmt, q, (Institution.name, Institution.city, Institution.description))
        stmt = stmt.order_by(Institution.name.asc(), Institution.id.desc())
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def list_institution_states(self) -> list[str]:
        rows = self.db.scalars(
            select(Institution.state)
            .where(
                Institution.status == "approved",
                Institution.state != "",
                Institution.deleted_at.is_(None),
            )
            .distinct()
            .order_by(Institution.state.asc())
        ).all()
        return [str(s) for s in rows]

    def get_institution_by_slug(self, slug: str, *, public_only: bool = True) -> Institution:
        stmt = select(Institution).where(
            Institution.slug == slug.strip().lower(), Institution.deleted_at.is_(None)
        )
        if public_only:
            stmt = stmt.where(Institution.status == "approved")
        row = self.db.scalar(stmt)
        if row is None:
            raise NotFoundError("Institution not found.")
        return row

    def submit_institution(
        self,
        actor: User,
        *,
        name: str,
        institution_type: str = "university",
        state: str = "",
        city: str = "",
        website_url: str = "",
        contact_email: str = "",
        description: str = "",
    ) -> Institution:
        clean_name = (name or "").strip()
        if len(clean_name) < 3:
            raise BadRequestError("Institution name must be at least 3 characters.")
        clean_type = (
            institution_type if institution_type in VALID_INSTITUTION_TYPES else "university"
        )
        safe_url = _safe_http_url(website_url)
        clean_email = _validate_email(contact_email) if (contact_email or "").strip() else ""

        base_slug = _slugify(clean_name, fallback="institution")
        candidate = base_slug
        suffix = 1
        while self.db.scalar(select(Institution).where(Institution.slug == candidate)) is not None:
            suffix += 1
            candidate = f"{base_slug}-{suffix}"

        row = Institution(
            slug=candidate,
            name=clean_name[:220],
            institution_type=clean_type,
            state=state.strip()[:100],
            city=city.strip()[:100],
            website_url=safe_url,
            contact_email=clean_email,
            description=description.strip(),
            submitted_by=actor.id,
            status="pending",
        )
        self.db.add(row)
        self.db.flush()
        self.audit.record(
            action="help.institution.submit",
            actor=actor,
            entity_type="institution",
            entity_id=row.id,
            change_summary={"slug": row.slug, "status": "pending"},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def update_institution_status(self, actor: User, inst_id: int, status: str) -> Institution:
        row = self.db.scalar(
            select(Institution).where(Institution.id == inst_id, Institution.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Institution not found.")
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_INSTITUTION_STATUSES,
            entity_type="institution",
            action="admin.institution.status",
            extra_summary={"slug": row.slug},
        )
        return row

    def delete_institution(self, actor: User, inst_id: int) -> None:
        row = self.db.scalar(
            select(Institution).where(Institution.id == inst_id, Institution.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Institution not found.")
        row.soft_delete()
        self.audit.record(
            action="admin.institution.delete",
            actor=actor,
            entity_type="institution",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    # --- Membership / Promotional Plans (Informational Only) ---
    def list_plans(self, *, active_only: bool = True) -> list[MembershipPlan]:
        stmt = select(MembershipPlan)
        if active_only:
            stmt = stmt.where(MembershipPlan.is_active.is_(True))
        stmt = stmt.order_by(MembershipPlan.sort_order.asc(), MembershipPlan.id.asc())
        return list(self.db.scalars(stmt).all())

    def get_plan(self, plan_id: int) -> MembershipPlan:
        row = self.db.scalar(select(MembershipPlan).where(MembershipPlan.id == plan_id))
        if row is None:
            raise NotFoundError("Membership plan not found.")
        return row

    def save_plan(
        self,
        actor: User,
        *,
        plan_id: int | None = None,
        name: str,
        slug: str = "",
        tagline: str = "",
        price_amount: str | Decimal | float | None = None,
        currency: str = "INR",
        duration_text: str = "",
        benefits: str | list[str] = "",
        is_featured: bool = False,
        is_active: bool = True,
        sort_order: int = 0,
    ) -> MembershipPlan:
        clean_name = (name or "").strip()
        if len(clean_name) < 2:
            raise BadRequestError("Plan name must be at least 2 characters.")
        clean_slug = _slugify(slug or clean_name, fallback="plan")[:120]
        dup = select(MembershipPlan).where(MembershipPlan.slug == clean_slug)
        if plan_id is not None:
            dup = dup.where(MembershipPlan.id != plan_id)
        if self.db.scalar(dup) is not None:
            raise ConflictError(f"A plan with slug '{clean_slug}' already exists.")

        parsed_price = _parse_price(price_amount)
        parsed_benefits = _parse_benefits(benefits)

        if plan_id is None:
            row = MembershipPlan(
                slug=clean_slug,
                name=clean_name[:160],
                tagline=tagline.strip()[:255],
                price_amount=parsed_price,
                currency=(currency or "INR").strip().upper()[:10] or "INR",
                duration_text=duration_text.strip()[:80],
                benefits_json=parsed_benefits,
                is_featured=is_featured,
                is_active=is_active,
                sort_order=sort_order,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.help_plan.create"
        else:
            row = self.get_plan(plan_id)
            row.slug = clean_slug
            row.name = clean_name[:160]
            row.tagline = tagline.strip()[:255]
            row.price_amount = parsed_price
            row.currency = (currency or "INR").strip().upper()[:10] or "INR"
            row.duration_text = duration_text.strip()[:80]
            row.benefits_json = parsed_benefits
            row.is_featured = is_featured
            row.is_active = is_active
            row.sort_order = sort_order
            action = "admin.help_plan.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="membership_plan",
            entity_id=row.id,
            change_summary={"slug": row.slug, "is_active": row.is_active},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_plan(self, actor: User, plan_id: int) -> None:
        row = self.get_plan(plan_id)
        self.audit.record(
            action="admin.help_plan.delete",
            actor=actor,
            entity_type="membership_plan",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.delete(row)
        self.db.commit()

    # --- Advertisement / Promotional Plan Enquiries ---
    def submit_ad_enquiry(
        self,
        *,
        organization: str,
        contact_name: str,
        email: str,
        phone: str = "",
        plan_id: int | None = None,
        message: str = "",
    ) -> AdvertisementEnquiry:
        clean_org = (organization or "").strip()
        clean_name = (contact_name or "").strip()
        if len(clean_org) < 2 or len(clean_name) < 2:
            raise BadRequestError("Organization and contact name are required.")
        clean_email = _validate_email(email)

        resolved_plan_id = None
        if plan_id is not None:
            plan = self.db.scalar(
                select(MembershipPlan).where(
                    MembershipPlan.id == plan_id, MembershipPlan.is_active.is_(True)
                )
            )
            if plan is None:
                raise BadRequestError("Selected promotional plan was not found.")
            resolved_plan_id = plan.id

        year = utcnow().year
        prefix = f"CRN-ADV-{year}-"
        cnt = int(
            self.db.scalar(
                select(func.count(AdvertisementEnquiry.id)).where(
                    AdvertisementEnquiry.reference_no.like(f"{prefix}%")
                )
            )
            or 0
        )
        ref_no = f"{prefix}{cnt + 1:05d}"

        row = AdvertisementEnquiry(
            reference_no=ref_no,
            organization=clean_org[:200],
            contact_name=clean_name[:150],
            email=clean_email,
            phone=phone.strip()[:30],
            plan_id=resolved_plan_id,
            message=message.strip(),
            status="new",
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def list_ad_enquiries(self, *, status: str = "") -> list[AdvertisementEnquiry]:
        stmt = select(AdvertisementEnquiry).options(selectinload(AdvertisementEnquiry.plan))
        if status in VALID_AD_ENQUIRY_STATUSES:
            stmt = stmt.where(AdvertisementEnquiry.status == status)
        stmt = stmt.order_by(AdvertisementEnquiry.created_at.desc(), AdvertisementEnquiry.id.desc())
        return list(self.db.scalars(stmt).all())

    def update_ad_enquiry_status(
        self, actor: User, enquiry_id: int, status: str
    ) -> AdvertisementEnquiry:
        row = self.db.scalar(
            select(AdvertisementEnquiry).where(AdvertisementEnquiry.id == enquiry_id)
        )
        if row is None:
            raise NotFoundError("Advertisement enquiry not found.")
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_AD_ENQUIRY_STATUSES,
            entity_type="advertisement_enquiry",
            action="admin.ad_enquiry.status",
            extra_summary={"reference_no": row.reference_no},
        )
        return row

    # --- Serializers ---
    @staticmethod
    def serialize_opportunity(o: Opportunity) -> dict[str, Any]:
        return {
            "id": o.id,
            "slug": o.slug,
            "opportunity_type": o.opportunity_type,
            "title": o.title,
            "organization": o.organization,
            "location": o.location,
            "closing_date": o.closing_date.isoformat() if o.closing_date else None,
            "summary": o.summary,
            "details_html": o.details_html,
            "apply_url": o.apply_url,
            "is_featured": o.is_featured,
            "status": o.status,
        }

    @staticmethod
    def serialize_institution(i: Institution) -> dict[str, Any]:
        return {
            "id": i.id,
            "slug": i.slug,
            "name": i.name,
            "institution_type": i.institution_type,
            "state": i.state,
            "city": i.city,
            "website_url": i.website_url,
            "contact_email": i.contact_email,
            "description": i.description,
            "status": i.status,
        }

    @staticmethod
    def serialize_plan(p: MembershipPlan) -> dict[str, Any]:
        return {
            "id": p.id,
            "slug": p.slug,
            "name": p.name,
            "tagline": p.tagline,
            "price_amount": float(p.price_amount) if p.price_amount is not None else None,
            "currency": p.currency,
            "duration_text": p.duration_text,
            "benefits": p.benefits_json or [],
            "is_featured": p.is_featured,
            "is_active": p.is_active,
        }
