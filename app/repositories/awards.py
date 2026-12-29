"""Data-access layer for Awards, categories, nominations, and winners (P08, P65–P74)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.awards import Award, AwardCategory, AwardWinner, Nomination


class AwardsRepository:
    """Encapsulates SQLAlchemy queries for Phase 4 Awards & Nominations."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_public_awards(
        self,
        *,
        award_type: str | None = None,
        year: int | None = None,
    ) -> list[Award]:
        stmt = (
            select(Award)
            .options(selectinload(Award.categories))
            .where(Award.status.in_(("open", "closed")), Award.deleted_at.is_(None))
        )
        if award_type:
            stmt = stmt.where(Award.award_type == award_type.strip().lower())
        if year is not None:
            stmt = stmt.where(Award.year == year)
        stmt = stmt.order_by(Award.is_featured.desc(), Award.year.desc(), Award.id.desc())
        return list(self.db.scalars(stmt).all())

    def get_public_award_by_slug(self, slug: str) -> Award | None:
        stmt = (
            select(Award)
            .options(selectinload(Award.categories))
            .where(
                Award.slug == slug.strip().lower(),
                Award.status.in_(("open", "closed")),
                Award.deleted_at.is_(None),
            )
        )
        return self.db.scalar(stmt)

    def get_category_for_award(self, category_id: int, award_id: int) -> AwardCategory | None:
        return self.db.scalar(
            select(AwardCategory).where(
                AwardCategory.id == category_id, AwardCategory.award_id == award_id
            )
        )

    def list_all_categories(self) -> list[AwardCategory]:
        stmt = (
            select(AwardCategory)
            .options(selectinload(AwardCategory.award))
            .order_by(AwardCategory.sort_order, AwardCategory.name)
        )
        return list(self.db.scalars(stmt).all())

    def count_nominations_for_year(self, year: int) -> int:
        prefix = f"CRN-NOM-{year}-"
        return int(
            self.db.scalar(
                select(func.count(Nomination.id)).where(Nomination.reference_no.like(f"{prefix}%"))
            )
            or 0
        )

    def get_nomination_by_ref_and_email(self, ref: str, email: str) -> Nomination | None:
        stmt = (
            select(Nomination)
            .options(selectinload(Nomination.award), selectinload(Nomination.category))
            .where(
                Nomination.reference_no == ref.strip().upper(),
                Nomination.nominee_email == email.strip().lower(),
                Nomination.deleted_at.is_(None),
            )
        )
        return self.db.scalar(stmt)

    def list_user_nominations(self, user_id: int) -> list[Nomination]:
        stmt = (
            select(Nomination)
            .options(selectinload(Nomination.award), selectinload(Nomination.category))
            .where(Nomination.user_id == user_id, Nomination.deleted_at.is_(None))
            .order_by(Nomination.created_at.desc(), Nomination.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def list_published_winners(
        self,
        *,
        year: int | None = None,
        award_slug: str | None = None,
    ) -> list[AwardWinner]:
        stmt = (
            select(AwardWinner)
            .options(selectinload(AwardWinner.award), selectinload(AwardWinner.category))
            .where(AwardWinner.is_published.is_(True))
        )
        if year is not None:
            stmt = stmt.where(AwardWinner.year == year)
        if award_slug and award_slug.strip():
            stmt = stmt.join(Award, AwardWinner.award_id == Award.id).where(
                Award.slug == award_slug.strip().lower()
            )
        stmt = stmt.order_by(AwardWinner.year.desc(), AwardWinner.id.desc())
        return list(self.db.scalars(stmt).all())

    def list_winner_years(self) -> list[int]:
        stmt = (
            select(AwardWinner.year)
            .where(AwardWinner.is_published.is_(True))
            .distinct()
            .order_by(AwardWinner.year.desc())
        )
        return [int(y) for y in self.db.scalars(stmt).all()]
