"""Application Framework service: configurable forms, validation, workflow & status history."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.applications import (
    Application,
    ApplicationDocument,
    ApplicationForm,
    ApplicationStatusHistory,
)
from app.models.base import utcnow
from app.models.identity import User
from app.services.audit_service import AuditService

ALLOWED_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"submitted", "withdrawn"}),
    "submitted": frozenset({"under_review", "approved", "rejected", "needs_changes", "withdrawn"}),
    "under_review": frozenset({"approved", "rejected", "needs_changes", "withdrawn"}),
    "needs_changes": frozenset({"submitted", "under_review", "withdrawn"}),
    "approved": frozenset({"completed"}),
    "rejected": frozenset(),
    "completed": frozenset(),
    "withdrawn": frozenset(),
}


def format_fee_display(amount: Any, currency: str = "INR") -> str:
    """Format an informational fee amount (no payment gateway)."""
    if amount is None:
        return "Free / No Fee"
    val = float(amount)
    if val <= 0:
        return "Free / No Fee"
    return f"{currency} {val:,.2f}"


class ApplicationService:
    """Reusable engine backing module forms, dynamic /apply forms, and status timelines."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    def _next_reference_no(self) -> str:
        year = utcnow().year
        prefix = f"CRN-APP-{year}-"
        cnt = int(
            self.db.scalar(
                select(func.count(Application.id)).where(
                    Application.reference_no.like(f"{prefix}%")
                )
            )
            or 0
        )
        return f"{prefix}{cnt + 1:05d}"

    def list_forms(
        self, *, active_only: bool = True, module: str | None = None
    ) -> list[ApplicationForm]:
        stmt = select(ApplicationForm).options(selectinload(ApplicationForm.fields))
        if active_only:
            stmt = stmt.where(ApplicationForm.is_active.is_(True))
        if module:
            stmt = stmt.where(ApplicationForm.module == module.strip().lower())
        stmt = stmt.order_by(ApplicationForm.sort_order, ApplicationForm.id)
        return list(self.db.scalars(stmt).all())

    def get_form_by_key(self, form_key: str, *, active_only: bool = True) -> ApplicationForm | None:
        stmt = (
            select(ApplicationForm)
            .options(selectinload(ApplicationForm.fields))
            .where(ApplicationForm.form_key == form_key.strip().lower())
        )
        if active_only:
            stmt = stmt.where(ApplicationForm.is_active.is_(True))
        return self.db.scalar(stmt)

    def serialize_form(self, form: ApplicationForm) -> dict[str, Any]:
        return {
            "id": form.id,
            "form_key": form.form_key,
            "title": form.title,
            "module": form.module,
            "description": form.description,
            "requires_login": form.requires_login,
            "fee_amount": float(form.fee_amount) if form.fee_amount is not None else None,
            "fee_currency": form.fee_currency,
            "fee_display": format_fee_display(form.fee_amount, form.fee_currency),
            "fee_note": form.fee_note,
            "fields": [
                {
                    "section_key": f.section_key,
                    "section_title": f.section_title,
                    "field_key": f.field_key,
                    "label": f.label,
                    "field_type": f.field_type,
                    "is_required": f.is_required,
                    "options": list(f.options_json or []),
                    "validation": dict(f.validation_json or {}),
                }
                for f in form.fields
            ],
        }

    def validate_answers(
        self,
        form: ApplicationForm,
        answers: dict[str, Any],
        *,
        uploaded_field_keys: set[str] | None = None,
    ) -> dict[str, Any]:
        """Validate submitted answers against configurable FormField definitions."""
        uploaded = uploaded_field_keys or set()
        cleaned: dict[str, Any] = {}
        for field in form.fields:
            raw = answers.get(field.field_key)
            if field.field_type == "file":
                if field.is_required and field.field_key not in uploaded:
                    raise BadRequestError(f"Please upload a file for '{field.label}'.")
                continue
            if field.field_type == "checkbox":
                val = raw in (True, "true", "1", "on", "yes")
                if field.is_required and not val:
                    raise BadRequestError(f"Please confirm '{field.label}'.")
                cleaned[field.field_key] = val
                continue
            text_val = "" if raw is None else (raw if isinstance(raw, list) else str(raw).strip())
            if field.is_required and (text_val == "" or text_val == []):
                raise BadRequestError(f"'{field.label}' is required.")
            cleaned[field.field_key] = text_val
        return cleaned

    def create_application(
        self,
        *,
        form_key: str,
        user_id: int | None = None,
        answers: dict[str, Any] | None = None,
        entity_type: str = "",
        entity_id: int | None = None,
        document_file_ids: list[tuple[str, int]] | None = None,
        referral_code: str = "",
        status: str = "submitted",
        validate_fields: bool = False,
        note: str = "Application submitted.",
        commit: bool = True,
    ) -> Application | None:
        """Create a unified Application with initial status history and optional documents."""
        form = self.get_form_by_key(form_key, active_only=True)
        if form is None:
            return None

        uploaded_keys = {k for k, _ in (document_file_ids or [])}
        final_answers = (
            self.validate_answers(form, answers or {}, uploaded_field_keys=uploaded_keys)
            if validate_fields
            else dict(answers or {})
        )
        now = utcnow()
        app_row = Application(
            reference_no=self._next_reference_no(),
            form_id=form.id,
            user_id=user_id,
            entity_type=entity_type.strip()[:60],
            entity_id=entity_id,
            status=status,
            answers_json=final_answers,
            referral_code=referral_code.strip()[:60],
            submitted_at=now if status == "submitted" else None,
        )
        self.db.add(app_row)
        self.db.flush()

        for field_key, file_id in document_file_ids or []:
            self.db.add(
                ApplicationDocument(
                    application_id=app_row.id,
                    field_key=field_key[:80],
                    file_id=file_id,
                )
            )

        self.db.add(
            ApplicationStatusHistory(
                application_id=app_row.id,
                from_status="",
                to_status=status,
                actor_id=user_id,
                note=note,
                created_at=now,
            )
        )
        if commit:
            self.db.commit()
            self.db.refresh(app_row)
        return app_row

    def transition_status(
        self,
        application_id: int,
        new_status: str,
        *,
        actor: User,
        note: str = "",
    ) -> Application:
        row = self.db.scalar(
            select(Application).where(
                Application.id == application_id, Application.deleted_at.is_(None)
            )
        )
        if row is None:
            raise NotFoundError("Application not found.")
        allowed = ALLOWED_STATUS_TRANSITIONS.get(row.status, frozenset())
        if new_status not in allowed:
            raise BadRequestError(
                f"Cannot transition application from '{row.status}' to '{new_status}'."
            )
        prev = row.status
        row.status = new_status
        now = utcnow()
        if new_status == "submitted":
            row.submitted_at = now
        if new_status in ("approved", "rejected", "completed"):
            row.decided_at = now
            row.decided_by = actor.id
            row.decision_note = note.strip()

        self.db.add(
            ApplicationStatusHistory(
                application_id=row.id,
                from_status=prev,
                to_status=new_status,
                actor_id=actor.id,
                note=note.strip(),
                created_at=now,
            )
        )
        self.audit.record(
            action="application.status_change",
            actor=actor,
            entity_type="application",
            entity_id=row.id,
            change_summary={"from": prev, "to": new_status, "note": note.strip()[:200]},
            commit=False,
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def list_user_applications(self, user_id: int) -> list[dict[str, Any]]:
        stmt = (
            select(Application)
            .options(selectinload(Application.form), selectinload(Application.history))
            .where(Application.user_id == user_id, Application.deleted_at.is_(None))
            .order_by(Application.created_at.desc(), Application.id.desc())
        )
        rows = list(self.db.scalars(stmt).all())
        return [self.serialize_application(r) for r in rows]

    def get_user_application(self, application_id: int, user_id: int) -> dict[str, Any]:
        stmt = (
            select(Application)
            .options(
                selectinload(Application.form),
                selectinload(Application.documents),
                selectinload(Application.history),
            )
            .where(
                Application.id == application_id,
                Application.user_id == user_id,
                Application.deleted_at.is_(None),
            )
        )
        row = self.db.scalar(stmt)
        if row is None:
            raise NotFoundError("Application not found.")
        return self.serialize_application(row, include_details=True)

    def serialize_application(
        self, row: Application, *, include_details: bool = False
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": row.id,
            "reference_no": row.reference_no,
            "form_key": row.form.form_key if row.form else "",
            "form_title": row.form.title if row.form else "",
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "status": row.status,
            "submitted_at": row.submitted_at.isoformat() if row.submitted_at else None,
            "created_at": row.created_at.isoformat(),
        }
        if include_details:
            data["answers"] = dict(row.answers_json or {})
            data["decision_note"] = row.decision_note
            data["documents"] = [
                {
                    "id": d.id,
                    "field_key": d.field_key,
                    "file_id": d.file_id,
                    "is_verified": d.is_verified,
                }
                for d in row.documents
            ]
            data["history"] = [
                {
                    "from_status": h.from_status,
                    "to_status": h.to_status,
                    "note": h.note,
                    "created_at": h.created_at.isoformat(),
                }
                for h in row.history
            ]
        return data
