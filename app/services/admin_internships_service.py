"""Admin Internships & Programs service (ADM08): programs, batches, applications, certificates."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.sanitize import sanitize_html
from app.models.base import utcnow
from app.models.education import Batch, Certificate, Program, ProgramApplication
from app.models.identity import User
from app.services.admin_crud import (
    PaginatedResult,
    apply_search,
    change_status_with_audit,
    paginate_query,
)
from app.services.audit_service import AuditService

VALID_PROGRAM_TYPES: tuple[str, ...] = (
    "internship",
    "training",
    "certification",
    "fdp",
    "assessment",
)
VALID_PROGRAM_STATUSES: tuple[str, ...] = ("draft", "open", "closed")
VALID_BATCH_STATUSES: tuple[str, ...] = ("upcoming", "active", "completed")
VALID_APPLICATION_STATUSES: tuple[str, ...] = (
    "submitted",
    "under_review",
    "approved",
    "rejected",
    "completed",
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")[:150] or "program"


def _parse_date(raw: str | None) -> date | None:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise BadRequestError("Invalid date format (expected YYYY-MM-DD).") from exc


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


class AdminInternshipsService:
    """Provides ADM08 management for programs, batches, enrollments, results, and certificates."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    def list_programs(
        self,
        *,
        q: str = "",
        program_type: str = "",
        status: str = "",
        page: int = 1,
        per_page: int = 50,
    ) -> PaginatedResult:
        stmt = select(Program).where(Program.deleted_at.is_(None))
        if program_type in VALID_PROGRAM_TYPES:
            stmt = stmt.where(Program.program_type == program_type)
        if status in VALID_PROGRAM_STATUSES:
            stmt = stmt.where(Program.status == status)
        stmt = apply_search(stmt, q, (Program.title, Program.slug, Program.summary))
        stmt = stmt.order_by(Program.is_featured.desc(), Program.id.desc())
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def get_program_full(self, program_id: int) -> Program:
        row = self.db.scalar(
            select(Program)
            .options(selectinload(Program.batches))
            .where(Program.id == program_id, Program.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Program not found.")
        return row

    def save_program(
        self,
        actor: User,
        *,
        program_id: int | None = None,
        title: str,
        slug: str = "",
        program_type: str = "internship",
        summary: str = "",
        description_html: str = "",
        eligibility_text: str = "",
        duration_text: str = "",
        fee_amount: str | Decimal | float | None = None,
        fee_currency: str = "INR",
        fee_note: str = "",
        instructions: str = "",
        status: str = "open",
        is_featured: bool = False,
    ) -> Program:
        clean_title = (title or "").strip()
        if len(clean_title) < 3:
            raise BadRequestError("Program title must be at least 3 characters.")
        if program_type not in VALID_PROGRAM_TYPES:
            raise BadRequestError("Invalid program type.")
        if status not in VALID_PROGRAM_STATUSES:
            raise BadRequestError("Invalid program status.")

        clean_slug = _slugify(slug or clean_title)
        dup_stmt = select(Program).where(Program.slug == clean_slug)
        if program_id is not None:
            dup_stmt = dup_stmt.where(Program.id != program_id)
        if self.db.scalar(dup_stmt) is not None:
            raise ConflictError(f"A program with slug '{clean_slug}' already exists.")

        parsed_fee = _parse_fee(fee_amount)
        sanitized_html = sanitize_html(description_html or "")
        clean_curr = (fee_currency or "INR").strip().upper()[:10] or "INR"

        if program_id is None:
            row = Program(
                title=clean_title[:200],
                slug=clean_slug,
                program_type=program_type,
                summary=summary.strip(),
                description_html=sanitized_html,
                eligibility_text=eligibility_text.strip(),
                duration_text=duration_text.strip()[:100],
                fee_amount=parsed_fee,
                fee_currency=clean_curr,
                fee_note=fee_note.strip()[:255],
                instructions=instructions.strip(),
                status=status,
                is_featured=is_featured,
            )
            self.db.add(row)
            self.db.flush()
            action = "admin.program.create"
        else:
            row = self.get_program_full(program_id)
            row.title = clean_title[:200]
            row.slug = clean_slug
            row.program_type = program_type
            row.summary = summary.strip()
            row.description_html = sanitized_html
            row.eligibility_text = eligibility_text.strip()
            row.duration_text = duration_text.strip()[:100]
            row.fee_amount = parsed_fee
            row.fee_currency = clean_curr
            row.fee_note = fee_note.strip()[:255]
            row.instructions = instructions.strip()
            row.status = status
            row.is_featured = is_featured
            action = "admin.program.update"

        self.audit.record(
            action=action,
            actor=actor,
            entity_type="program",
            entity_id=row.id,
            change_summary={"slug": row.slug, "status": row.status},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_program(self, actor: User, program_id: int) -> None:
        row = self.get_program_full(program_id)
        row.soft_delete()
        self.audit.record(
            action="admin.program.delete",
            actor=actor,
            entity_type="program",
            entity_id=row.id,
            change_summary={"slug": row.slug},
            commit=False,
        )
        self.db.commit()

    # --- Batches ---
    def create_batch(
        self,
        actor: User,
        *,
        program_id: int,
        code: str,
        title: str,
        start_date: str | None = None,
        end_date: str | None = None,
        capacity: int = 50,
        status: str = "upcoming",
    ) -> Batch:
        self.get_program_full(program_id)
        clean_code = (code or "").strip().upper()[:50]
        clean_title = (title or "").strip()
        if not clean_code or len(clean_title) < 2:
            raise BadRequestError("Batch code and title are required.")
        if status not in VALID_BATCH_STATUSES:
            raise BadRequestError("Invalid batch status.")
        if self.db.scalar(select(Batch).where(Batch.code == clean_code)) is not None:
            raise ConflictError(f"Batch code '{clean_code}' already exists.")
        s_date = _parse_date(start_date)
        e_date = _parse_date(end_date)
        if s_date and e_date and e_date < s_date:
            raise BadRequestError("Batch end date cannot be before start date.")

        batch = Batch(
            program_id=program_id,
            code=clean_code,
            title=clean_title[:150],
            start_date=s_date,
            end_date=e_date,
            capacity=max(1, capacity),
            status=status,
        )
        self.db.add(batch)
        self.db.flush()
        self.audit.record(
            action="admin.batch.create",
            actor=actor,
            entity_type="batch",
            entity_id=batch.id,
            change_summary={"program_id": program_id, "code": batch.code},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(batch)
        return batch

    def update_batch_status(self, actor: User, batch_id: int, status: str) -> Batch:
        batch = self.db.scalar(select(Batch).where(Batch.id == batch_id))
        if batch is None:
            raise NotFoundError("Batch not found.")
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=batch,
            new_status=status,
            allowed_statuses=VALID_BATCH_STATUSES,
            entity_type="batch",
            action="admin.batch.status",
            extra_summary={"code": batch.code},
        )
        return batch

    def delete_batch(self, actor: User, batch_id: int) -> Batch:
        batch = self.db.scalar(select(Batch).where(Batch.id == batch_id))
        if batch is None:
            raise NotFoundError("Batch not found.")
        self.audit.record(
            action="admin.batch.delete",
            actor=actor,
            entity_type="batch",
            entity_id=batch.id,
            change_summary={"program_id": batch.program_id, "code": batch.code},
            commit=False,
        )
        self.db.delete(batch)
        self.db.commit()
        return batch

    # --- Enrollments / Applications & Certificates ---
    def list_applications(self, program_id: int) -> list[ProgramApplication]:
        self.get_program_full(program_id)
        stmt = (
            select(ProgramApplication)
            .options(selectinload(ProgramApplication.batch))
            .where(
                ProgramApplication.program_id == program_id,
                ProgramApplication.deleted_at.is_(None),
            )
            .order_by(ProgramApplication.created_at.desc(), ProgramApplication.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def update_application(
        self,
        actor: User,
        application_id: int,
        *,
        status: str,
        batch_id: int | None = None,
    ) -> ProgramApplication:
        app_row = self.db.scalar(
            select(ProgramApplication).where(
                ProgramApplication.id == application_id,
                ProgramApplication.deleted_at.is_(None),
            )
        )
        if app_row is None:
            raise NotFoundError("Program application not found.")
        if batch_id is not None:
            batch = self.db.scalar(
                select(Batch).where(Batch.id == batch_id, Batch.program_id == app_row.program_id)
            )
            if batch is None:
                raise BadRequestError("Selected batch does not belong to this program.")
            app_row.batch_id = batch.id
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=app_row,
            new_status=status,
            allowed_statuses=VALID_APPLICATION_STATUSES,
            entity_type="program_application",
            action="admin.program_application.status",
            extra_summary={"reference_no": app_row.reference_no, "batch_id": app_row.batch_id},
        )
        return app_row

    def list_certificates(self, program_id: int) -> list[Certificate]:
        stmt = (
            select(Certificate)
            .where(Certificate.source_type == "program", Certificate.source_id == program_id)
            .order_by(Certificate.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def issue_certificate(self, actor: User, application_id: int) -> Certificate:
        app_row = self.db.scalar(
            select(ProgramApplication).where(
                ProgramApplication.id == application_id,
                ProgramApplication.deleted_at.is_(None),
            )
        )
        if app_row is None:
            raise NotFoundError("Program application not found.")
        program = self.get_program_full(app_row.program_id)

        year = utcnow().year
        prefix = f"CRN-CERT-{year}-"
        cnt = int(
            self.db.scalar(
                select(func.count(Certificate.id)).where(
                    Certificate.certificate_no.like(f"{prefix}%")
                )
            )
            or 0
        )
        cert_no = f"{prefix}{cnt + 1:06d}"

        cert = Certificate(
            certificate_no=cert_no,
            user_id=app_row.user_id,
            holder_name=app_row.full_name,
            source_type="program",
            source_id=program.id,
            program_title=program.title,
            issued_on=utcnow().date(),
            status="valid",
            issued_by=actor.id,
        )
        self.db.add(cert)
        app_row.status = "completed"
        self.audit.record(
            action="admin.program.certificate_issue",
            actor=actor,
            entity_type="certificate",
            change_summary={"certificate_no": cert_no, "application_id": app_row.id},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(cert)
        return cert

    def revoke_certificate(self, actor: User, certificate_id: int, reason: str) -> Certificate:
        cert = self.db.scalar(select(Certificate).where(Certificate.id == certificate_id))
        if cert is None:
            raise NotFoundError("Certificate not found.")
        clean_reason = (reason or "").strip()[:255]
        if not clean_reason:
            raise BadRequestError("A revocation reason is required.")
        cert.status = "revoked"
        cert.revoked_reason = clean_reason
        cert.revoked_by = actor.id
        self.audit.record(
            action="admin.certificate.revoke",
            actor=actor,
            entity_type="certificate",
            entity_id=cert.id,
            change_summary={"certificate_no": cert.certificate_no, "reason": clean_reason},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(cert)
        return cert

    @staticmethod
    def serialize_program(p: Program) -> dict[str, Any]:
        return {
            "id": p.id,
            "slug": p.slug,
            "title": p.title,
            "program_type": p.program_type,
            "duration_text": p.duration_text,
            "fee_amount": float(p.fee_amount) if p.fee_amount is not None else None,
            "fee_currency": p.fee_currency,
            "status": p.status,
            "is_featured": p.is_featured,
        }
