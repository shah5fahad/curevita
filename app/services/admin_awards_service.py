"""Admin Awards & Nominations service (ADM14 & ADM15): awards, categories, review & winners."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.sanitize import sanitize_html
from app.models.applications import ApplicationDocument
from app.models.awards import Award, AwardCategory, AwardWinner, Nomination
from app.models.base import utcnow
from app.models.identity import User
from app.services.admin_crud import (
    PaginatedResult,
    apply_search,
    change_status_with_audit,
    paginate_query,
)
from app.services.audit_service import AuditService

VALID_AWARD_TYPES: tuple[str, ...] = (
    "research",
    "academic",
    "institutional",
    "professional",
    "honorary_doctorate",
)
VALID_AWARD_STATUSES: tuple[str, ...] = ("draft", "open", "closed")
VALID_NOMINATION_STATUSES: tuple[str, ...] = (
    "submitted",
    "under_review",
    "approved",
    "rejected",
    "needs_changes",
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")[:160] or "award"


def _parse_date(raw: str | None) -> date | None:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise BadRequestError("Invalid deadline date format (expected YYYY-MM-DD).") from exc


def _parse_fee(raw: str | Decimal | float | None) -> Decimal | None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    try:
        val = Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise BadRequestError("Fee amount must be a valid number.") from exc
    if val < 0:
        raise BadRequestError("Fee amount cannot be negative.")
    return val.quantize(Decimal("0.01"))


class AdminAwardsService:
    """Provides ADM14 award/category CRUD and ADM15 nomination review & winner publishing."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    # --- ADM14 Awards & Categories ---
    def list_awards(
        self,
        *,
        q: str = "",
        award_type: str = "",
        status: str = "",
    ) -> list[Award]:
        stmt = (
            select(Award).options(selectinload(Award.categories)).where(Award.deleted_at.is_(None))
        )
        if award_type in VALID_AWARD_TYPES:
            stmt = stmt.where(Award.award_type == award_type)
        if status in VALID_AWARD_STATUSES:
            stmt = stmt.where(Award.status == status)
        stmt = apply_search(stmt, q, (Award.title, Award.slug, Award.summary))
        stmt = stmt.order_by(Award.year.desc(), Award.id.desc())
        return list(self.db.scalars(stmt).all())

    def get_award(self, award_id: int) -> Award:
        row = self.db.scalar(
            select(Award)
            .options(selectinload(Award.categories))
            .where(Award.id == award_id, Award.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Award not found.")
        return row

    def save_award(
        self,
        actor: User,
        *,
        award_id: int | None = None,
        title: str,
        slug: str = "",
        year: int,
        award_type: str = "research",
        summary: str = "",
        eligibility_html: str = "",
        guidelines_html: str = "",
        fee_amount: str | Decimal | float | None = None,
        fee_currency: str = "INR",
        fee_note: str = "",
        nomination_deadline: str | None = None,
        status: str = "open",
        is_featured: bool = False,
    ) -> Award:
        clean_title = (title or "").strip()
        if len(clean_title) < 3:
            raise BadRequestError("Award title must be at least 3 characters.")
        if award_type not in VALID_AWARD_TYPES:
            raise BadRequestError("Invalid award type.")
        if status not in VALID_AWARD_STATUSES:
            raise BadRequestError("Invalid award status.")
        clean_slug = _slugify(slug or clean_title)

        dup = select(Award).where(Award.slug == clean_slug)
        if award_id is not None:
            dup = dup.where(Award.id != award_id)
        if self.db.scalar(dup) is not None:
            raise ConflictError(f"An award with slug '{clean_slug}' already exists.")

        parsed_fee = _parse_fee(fee_amount)
        if award_id is None:
            row = Award(
                title=clean_title[:220],
                slug=clean_slug,
                year=year,
                award_type=award_type,
                summary=summary.strip(),
                eligibility_html=sanitize_html(eligibility_html or ""),
                guidelines_html=sanitize_html(guidelines_html or ""),
                fee_amount=parsed_fee,
                fee_currency=(fee_currency or "INR").strip().upper()[:10] or "INR",
                fee_note=fee_note.strip()[:255],
                nomination_deadline=_parse_date(nomination_deadline),
                status=status,
                is_featured=is_featured,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.award.create"
        else:
            row = self.get_award(award_id)
            row.title = clean_title[:220]
            row.slug = clean_slug
            row.year = year
            row.award_type = award_type
            row.summary = summary.strip()
            row.eligibility_html = sanitize_html(eligibility_html or "")
            row.guidelines_html = sanitize_html(guidelines_html or "")
            row.fee_amount = parsed_fee
            row.fee_currency = (fee_currency or "INR").strip().upper()[:10] or "INR"
            row.fee_note = fee_note.strip()[:255]
            row.nomination_deadline = _parse_date(nomination_deadline)
            row.status = status
            row.is_featured = is_featured
            action = "admin.award.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="award",
            entity_id=row.id,
            change_summary={"slug": row.slug, "status": row.status},
            commit=False,
        )
        self.db.commit()
        return self.get_award(row.id)

    def delete_award(self, actor: User, award_id: int) -> None:
        row = self.get_award(award_id)
        row.soft_delete()
        self.audit.record(
            action="admin.award.delete",
            actor=actor,
            entity_type="award",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    def add_category(
        self,
        actor: User,
        *,
        award_id: int,
        name: str,
        subject_track: str = "",
        description: str = "",
        sort_order: int = 0,
    ) -> AwardCategory:
        self.get_award(award_id)
        clean_name = (name or "").strip()
        if len(clean_name) < 2:
            raise BadRequestError("Category name must be at least 2 characters.")
        cat = AwardCategory(
            award_id=award_id,
            name=clean_name[:150],
            subject_track=subject_track.strip()[:120],
            description=description.strip(),
            sort_order=sort_order,
        )
        self.db.add(cat)
        self.db.flush()
        self.audit.record(
            action="admin.award_category.create",
            actor=actor,
            entity_type="award_category",
            entity_id=cat.id,
            change_summary={"award_id": award_id, "name": cat.name},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(cat)
        return cat

    def delete_category(self, actor: User, category_id: int) -> AwardCategory:
        cat = self.db.scalar(select(AwardCategory).where(AwardCategory.id == category_id))
        if cat is None:
            raise NotFoundError("Award category not found.")
        self.audit.record(
            action="admin.award_category.delete",
            actor=actor,
            entity_type="award_category",
            entity_id=cat.id,
            change_summary={"award_id": cat.award_id, "name": cat.name},
            commit=False,
        )
        self.db.delete(cat)
        self.db.commit()
        return cat

    # --- ADM15 Nominations Review & Winners ---
    def list_nominations(
        self,
        *,
        q: str = "",
        status: str = "",
        award_id: int | None = None,
        page: int = 1,
        per_page: int = 25,
    ) -> PaginatedResult:
        stmt = (
            select(Nomination)
            .options(selectinload(Nomination.award), selectinload(Nomination.category))
            .where(Nomination.deleted_at.is_(None))
        )
        if status in VALID_NOMINATION_STATUSES:
            stmt = stmt.where(Nomination.status == status)
        if award_id is not None:
            stmt = stmt.where(Nomination.award_id == award_id)
        stmt = apply_search(
            stmt,
            q,
            (
                Nomination.reference_no,
                Nomination.nominee_name,
                Nomination.nominee_email,
                Nomination.organization,
            ),
        )
        stmt = stmt.order_by(Nomination.created_at.desc(), Nomination.id.desc())
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def get_nomination(self, nomination_id: int) -> Nomination:
        row = self.db.scalar(
            select(Nomination)
            .options(selectinload(Nomination.award), selectinload(Nomination.category))
            .where(Nomination.id == nomination_id, Nomination.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Nomination not found.")
        return row

    def list_nomination_documents(self, nomination: Nomination) -> list[ApplicationDocument]:
        if nomination.application_id is None:
            return []
        stmt = (
            select(ApplicationDocument)
            .where(ApplicationDocument.application_id == nomination.application_id)
            .order_by(ApplicationDocument.id.asc())
        )
        return list(self.db.scalars(stmt).all())

    def verify_document(
        self,
        actor: User,
        doc_id: int,
        *,
        is_verified: bool,
        note: str = "",
    ) -> ApplicationDocument:
        doc = self.db.scalar(select(ApplicationDocument).where(ApplicationDocument.id == doc_id))
        if doc is None:
            raise NotFoundError("Document not found.")
        doc.is_verified = is_verified
        doc.verified_by = actor.id
        doc.verified_at = utcnow()
        doc.verification_note = (note or "").strip()[:255]
        self.audit.record(
            action="admin.nomination.doc_verify",
            actor=actor,
            entity_type="application_document",
            entity_id=doc.id,
            change_summary={"is_verified": is_verified, "note": doc.verification_note},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(doc)
        return doc

    def update_nomination_status(
        self,
        actor: User,
        nomination_id: int,
        *,
        status: str,
        note: str = "",
    ) -> Nomination:
        row = self.get_nomination(nomination_id)
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_NOMINATION_STATUSES,
            entity_type="nomination",
            action="admin.nomination.status",
            note=note,
            extra_summary={"reference_no": row.reference_no},
        )
        return row

    def list_winners(self) -> list[AwardWinner]:
        stmt = (
            select(AwardWinner)
            .options(selectinload(AwardWinner.award), selectinload(AwardWinner.category))
            .order_by(AwardWinner.year.desc(), AwardWinner.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def publish_winner_from_nomination(
        self,
        actor: User,
        nomination_id: int,
        *,
        citation: str = "",
    ) -> AwardWinner:
        nom = self.get_nomination(nomination_id)
        existing = self.db.scalar(select(AwardWinner).where(AwardWinner.nomination_id == nom.id))
        if existing is not None:
            existing.is_published = True
            existing.published_at = utcnow()
            if citation.strip():
                existing.citation = citation.strip()
            winner = existing
        else:
            winner = AwardWinner(
                award_id=nom.award_id,
                category_id=nom.category_id,
                nomination_id=nom.id,
                year=nom.award.year if nom.award else utcnow().year,
                winner_name=nom.nominee_name,
                affiliation=nom.organization,
                citation=citation.strip(),
                is_published=True,
                published_at=utcnow(),
            )
            self.db.add(winner)
            nom.status = "approved"
            self.db.flush()

        self.audit.record(
            action="admin.award_winner.publish",
            actor=actor,
            entity_type="award_winner",
            entity_id=winner.id,
            change_summary={"nomination_id": nom.id, "winner_name": winner.winner_name},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(winner)
        return winner

    @staticmethod
    def serialize_award(a: Award) -> dict[str, Any]:
        return {
            "id": a.id,
            "slug": a.slug,
            "title": a.title,
            "year": a.year,
            "award_type": a.award_type,
            "status": a.status,
            "is_featured": a.is_featured,
            "categories": [
                {"id": c.id, "name": c.name, "subject_track": c.subject_track}
                for c in (a.categories or [])
            ],
        }
