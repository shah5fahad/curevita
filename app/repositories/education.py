"""Data-access layer for programs, batches, program applications, and certificates."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.education import Batch, Certificate, Program, ProgramApplication


class EducationRepository:
    """Encapsulates SQLAlchemy queries for education and certification entities."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_programs(
        self,
        *,
        program_type: str | None = None,
        status: str | None = None,
        q: str | None = None,
    ) -> list[Program]:
        conditions = [Program.deleted_at.is_(None), Program.status != "draft"]
        if program_type and program_type.strip():
            conditions.append(Program.program_type == program_type.strip().lower())
        if status and status.strip():
            conditions.append(Program.status == status.strip().lower())
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            conditions.append(or_(Program.title.ilike(pattern), Program.summary.ilike(pattern)))
        stmt = (
            select(Program)
            .options(selectinload(Program.batches))
            .where(*conditions)
            .order_by(Program.is_featured.desc(), Program.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def get_program_by_slug(self, slug: str) -> Program | None:
        stmt = (
            select(Program)
            .options(selectinload(Program.batches))
            .where(
                Program.slug == slug.strip().lower(),
                Program.deleted_at.is_(None),
                Program.status != "draft",
            )
        )
        return self.db.scalar(stmt)

    def get_program_by_id(self, program_id: int) -> Program | None:
        stmt = (
            select(Program)
            .options(selectinload(Program.batches))
            .where(
                Program.id == program_id,
                Program.deleted_at.is_(None),
                Program.status != "draft",
            )
        )
        return self.db.scalar(stmt)

    def get_batch_for_program(self, batch_id: int, program_id: int) -> Batch | None:
        stmt = select(Batch).where(Batch.id == batch_id, Batch.program_id == program_id)
        return self.db.scalar(stmt)

    def count_applications_for_year(self, year: int) -> int:
        prefix = f"CRN-INT-{year}-%"
        stmt = select(func.count(ProgramApplication.id)).where(
            ProgramApplication.reference_no.like(prefix)
        )
        return int(self.db.scalar(stmt) or 0)

    def add_application(self, app_obj: ProgramApplication) -> ProgramApplication:
        self.db.add(app_obj)
        self.db.flush()
        return app_obj

    def get_certificate_by_no(self, certificate_no: str) -> Certificate | None:
        stmt = select(Certificate).where(
            func.upper(Certificate.certificate_no) == certificate_no.strip().upper()
        )
        return self.db.scalar(stmt)
