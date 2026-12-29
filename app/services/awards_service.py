"""Business logic for Awards, categories, nominations (P70–P73), and winners (P74)."""

from typing import Any

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import BadRequestError
from app.core.sanitize import sanitize_html
from app.models.awards import Award, AwardWinner, Nomination
from app.models.base import utcnow
from app.models.identity import User
from app.repositories.awards import AwardsRepository
from app.schemas.awards import NominationCreate
from app.services.application_service import ApplicationService
from app.services.file_service import FileService
from app.services.payment_service import PaymentService


class AwardsService:
    """Provides award catalog, honorary doctorate, nominations with uploads, tracking & winners."""

    def __init__(self, db: Session, app_settings: Settings | None = None) -> None:
        self.db = db
        self.settings = app_settings or settings
        self.repo = AwardsRepository(db)

    def serialize_award(self, row: Award, *, include_details: bool = False) -> dict[str, Any]:
        fee_num = float(row.fee_amount) if row.fee_amount is not None else 0.0
        data: dict[str, Any] = {
            "id": row.id,
            "slug": row.slug,
            "title": row.title,
            "year": row.year,
            "award_type": row.award_type,
            "award_type_label": row.award_type.replace("_", " ").title(),
            "summary": row.summary,
            "fee_amount": fee_num if fee_num > 0 else None,
            "fee_currency": row.fee_currency,
            "fee_note": row.fee_note,
            "nomination_deadline": (
                row.nomination_deadline.strftime("%d %b %Y") if row.nomination_deadline else ""
            ),
            "status": row.status,
            "is_featured": row.is_featured,
            "url": f"/awards/{row.slug}",
            "categories": [
                {
                    "id": c.id,
                    "name": c.name,
                    "subject_track": c.subject_track,
                    "description": c.description,
                }
                for c in row.categories
            ],
        }
        if include_details:
            data["eligibility_html"] = sanitize_html(row.eligibility_html)
            data["guidelines_html"] = sanitize_html(row.guidelines_html)
        return data

    def list_awards(
        self, *, award_type: str | None = None, year: int | None = None
    ) -> list[dict[str, Any]]:
        return [
            self.serialize_award(a)
            for a in self.repo.list_public_awards(award_type=award_type, year=year)
        ]

    def get_award_detail(self, slug: str) -> dict[str, Any] | None:
        row = self.repo.get_public_award_by_slug(slug)
        if row is None:
            return None
        return self.serialize_award(row, include_details=True)

    def list_categories_grouped(self) -> list[dict[str, Any]]:
        return [
            {
                "id": c.id,
                "name": c.name,
                "subject_track": c.subject_track,
                "description": c.description,
                "award_title": c.award.title if c.award else "",
                "award_slug": c.award.slug if c.award else "",
            }
            for c in self.repo.list_all_categories()
        ]

    async def submit_nomination(
        self,
        award: Award,
        user: User,
        payload: NominationCreate,
        *,
        uploads: list[UploadFile] | None = None,
    ) -> Nomination:
        if award.status != "open":
            raise BadRequestError("Nominations for this award are currently closed.")
        if payload.category_id is not None and (
            self.repo.get_category_for_award(payload.category_id, award.id) is None
        ):
            raise BadRequestError("Selected award category does not belong to this award.")

        file_ids: list[int] = []
        if uploads:
            fs = FileService(self.db, app_settings=self.settings)
            for up in uploads[:3]:
                if up is not None and up.filename:
                    rec = await fs.save_upload(
                        up,
                        purpose="application",
                        uploaded_by=user.id,
                        is_public=False,
                    )
                    file_ids.append(rec.id)

        year = utcnow().year
        seq = self.repo.count_nominations_for_year(year) + 1
        ref_no = f"CRN-NOM-{year}-{seq:05d}"

        nom = Nomination(
            reference_no=ref_no,
            award_id=award.id,
            category_id=payload.category_id,
            user_id=user.id,
            nominee_type=payload.nominee_type,
            nominee_name=payload.nominee_name.strip(),
            nominee_email=payload.nominee_email,
            organization=payload.organization.strip(),
            statement=payload.statement.strip(),
            attachment_ids_json=file_ids,
            status="submitted",
        )
        self.db.add(nom)
        self.db.flush()

        unified = ApplicationService(self.db).create_application(
            form_key="award_nomination",
            user_id=user.id,
            answers={
                "award_id": award.id,
                "award_title": award.title,
                "nominee_type": nom.nominee_type,
                "nominee_name": nom.nominee_name,
                "nominee_email": nom.nominee_email,
                "organization": nom.organization,
            },
            entity_type="nomination",
            entity_id=nom.id,
            document_file_ids=[("nomination_doc", fid) for fid in file_ids],
            status="submitted",
            note=f"Award nomination {ref_no} submitted for {award.title}.",
            commit=False,
        )
        if unified is not None:
            nom.application_id = unified.id

        if award.fee_amount is not None and award.fee_amount > 0:
            PaymentService(self.db).create_record(
                user_id=user.id,
                payable_type="nomination",
                payable_id=nom.id,
                amount=award.fee_amount,
                currency=award.fee_currency,
                status="pending",
                payment_method_note="Offline bank/UPI (pending verification)",
                commit=False,
            )

        self.db.commit()
        self.db.refresh(nom)
        return nom

    def track_nomination(self, reference_no: str, email: str) -> dict[str, Any] | None:
        row = self.repo.get_nomination_by_ref_and_email(reference_no, email)
        if row is None:
            return None
        return {
            "reference_no": row.reference_no,
            "award_title": row.award.title if row.award else "",
            "category_name": row.category.name if row.category else "General",
            "nominee_type": row.nominee_type,
            "nominee_name": row.nominee_name,
            "status": row.status,
            "attachments_count": len(row.attachment_ids_json or []),
            "submitted_at": row.created_at.strftime("%d %b %Y"),
        }

    def list_winners(
        self, *, year: int | None = None, award_slug: str | None = None
    ) -> dict[str, Any]:
        rows = self.repo.list_published_winners(year=year, award_slug=award_slug)
        return {
            "items": [self._serialize_winner(w) for w in rows],
            "years": self.repo.list_winner_years(),
            "awards": [self.serialize_award(a) for a in self.repo.list_public_awards()],
        }

    def _serialize_winner(self, w: AwardWinner) -> dict[str, Any]:
        return {
            "id": w.id,
            "year": w.year,
            "winner_name": w.winner_name,
            "affiliation": w.affiliation,
            "citation": w.citation,
            "award_title": w.award.title if w.award else "",
            "award_slug": w.award.slug if w.award else "",
            "category_name": w.category.name if w.category else "",
        }
