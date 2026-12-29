"""Data-access layer for CMS pages, banners, menus, news, SEO, settings, journals, contact."""

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.cms import (
    Achievement,
    Banner,
    ContactMessage,
    LeadershipMember,
    Menu,
    MenuItem,
    NewsCategory,
    NewsItem,
    NewsletterSubscriber,
    Page,
    SEOMeta,
    Testimonial,
)
from app.models.settings import JournalReference, SiteSetting


class CMSRepository:
    """Encapsulates SQLAlchemy queries for CMS foundation entities."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_menus_with_items(self) -> list[Menu]:
        stmt = select(Menu).options(selectinload(Menu.items))
        return list(self.db.scalars(stmt).all())

    def get_menu_items(self, menu_id: int) -> list[MenuItem]:
        stmt = (
            select(MenuItem)
            .where(MenuItem.menu_id == menu_id, MenuItem.is_active.is_(True))
            .order_by(MenuItem.sort_order, MenuItem.id)
        )
        return list(self.db.scalars(stmt).all())

    def get_public_settings(self) -> list[SiteSetting]:
        return list(
            self.db.scalars(select(SiteSetting).where(SiteSetting.is_public.is_(True))).all()
        )

    def list_active_journals(self) -> list[JournalReference]:
        stmt = (
            select(JournalReference)
            .where(JournalReference.is_active.is_(True))
            .order_by(JournalReference.sort_order, JournalReference.code)
        )
        return list(self.db.scalars(stmt).all())

    def get_journal_by_code(self, code: str) -> JournalReference | None:
        return self.db.scalar(
            select(JournalReference).where(
                JournalReference.code == code.strip().upper(),
                JournalReference.is_active.is_(True),
            )
        )

    def list_active_banners(self, now: datetime) -> list[Banner]:
        stmt = (
            select(Banner)
            .where(
                Banner.is_active.is_(True),
                Banner.deleted_at.is_(None),
                or_(Banner.starts_at.is_(None), Banner.starts_at <= now),
                or_(Banner.ends_at.is_(None), Banner.ends_at >= now),
            )
            .order_by(Banner.sort_order, Banner.id)
        )
        return list(self.db.scalars(stmt).all())

    def get_published_page(self, slug: str) -> Page | None:
        stmt = (
            select(Page)
            .options(selectinload(Page.sections))
            .where(
                Page.slug == slug.strip().lower(),
                Page.status == "published",
                Page.deleted_at.is_(None),
            )
        )
        return self.db.scalar(stmt)

    def list_published_pages(self) -> list[Page]:
        stmt = select(Page).where(Page.status == "published", Page.deleted_at.is_(None))
        return list(self.db.scalars(stmt).all())

    def list_published_news(self, limit: int = 500) -> list[NewsItem]:
        stmt = (
            select(NewsItem)
            .where(NewsItem.status == "published", NewsItem.deleted_at.is_(None))
            .order_by(NewsItem.published_at.desc(), NewsItem.id.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def get_seo_by_path(self, path: str) -> SEOMeta | None:
        return self.db.scalar(select(SEOMeta).where(SEOMeta.path == path))

    def get_subscriber_by_email(self, email: str) -> NewsletterSubscriber | None:
        return self.db.scalar(
            select(NewsletterSubscriber).where(NewsletterSubscriber.email == email.strip().lower())
        )

    def add_subscriber(self, subscriber: NewsletterSubscriber) -> NewsletterSubscriber:
        self.db.add(subscriber)
        self.db.flush()
        return subscriber

    def add_contact_message(self, message: ContactMessage) -> ContactMessage:
        self.db.add(message)
        self.db.flush()
        return message

    # --- News & Notifications (P10 / P75–P76) ---
    def list_news_categories(self) -> list[NewsCategory]:
        stmt = select(NewsCategory).order_by(NewsCategory.sort_order, NewsCategory.name)
        return list(self.db.scalars(stmt).all())

    def search_published_news(
        self,
        *,
        category_slug: str | None = None,
        q: str | None = None,
        featured: bool | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> tuple[list[NewsItem], int]:
        conditions = [NewsItem.status == "published", NewsItem.deleted_at.is_(None)]
        stmt = select(NewsItem).options(selectinload(NewsItem.category))
        count_stmt = select(func.count(NewsItem.id))

        if category_slug:
            stmt = stmt.join(NewsCategory, NewsItem.category_id == NewsCategory.id)
            count_stmt = count_stmt.join(NewsCategory, NewsItem.category_id == NewsCategory.id)
            conditions.append(NewsCategory.slug == category_slug.strip().lower())
        if featured is not None:
            conditions.append(NewsItem.is_featured.is_(featured))
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            conditions.append(or_(NewsItem.title.ilike(pattern), NewsItem.summary.ilike(pattern)))

        total = int(self.db.scalar(count_stmt.where(*conditions)) or 0)
        offset = max(0, (page - 1) * page_size)
        rows = list(
            self.db.scalars(
                stmt.where(*conditions)
                .order_by(
                    NewsItem.is_featured.desc(),
                    NewsItem.published_at.desc(),
                    NewsItem.id.desc(),
                )
                .limit(page_size)
                .offset(offset)
            ).all()
        )
        return rows, total

    def get_published_news_by_slug(self, slug: str) -> NewsItem | None:
        stmt = (
            select(NewsItem)
            .options(selectinload(NewsItem.category))
            .where(
                NewsItem.slug == slug.strip().lower(),
                NewsItem.status == "published",
                NewsItem.deleted_at.is_(None),
            )
        )
        return self.db.scalar(stmt)

    # --- Testimonials (P14) ---
    def list_approved_testimonials(
        self,
        *,
        category: str | None = None,
        featured: bool | None = None,
    ) -> list[Testimonial]:
        conditions = [
            Testimonial.status == "approved",
            Testimonial.deleted_at.is_(None),
        ]
        if category and category.strip():
            conditions.append(Testimonial.category == category.strip().lower())
        if featured is not None:
            conditions.append(Testimonial.is_featured.is_(featured))
        stmt = (
            select(Testimonial)
            .where(*conditions)
            .order_by(Testimonial.is_featured.desc(), Testimonial.sort_order, Testimonial.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def list_testimonial_categories(self) -> list[str]:
        stmt = (
            select(Testimonial.category)
            .where(Testimonial.status == "approved", Testimonial.deleted_at.is_(None))
            .distinct()
            .order_by(Testimonial.category)
        )
        return [str(cat) for cat in self.db.scalars(stmt).all()]

    # --- About Us (P02) ---
    def list_active_leadership(self) -> list[LeadershipMember]:
        stmt = (
            select(LeadershipMember)
            .where(LeadershipMember.is_active.is_(True))
            .order_by(LeadershipMember.sort_order, LeadershipMember.id)
        )
        return list(self.db.scalars(stmt).all())

    def list_active_achievements(self) -> list[Achievement]:
        stmt = (
            select(Achievement)
            .where(Achievement.is_active.is_(True))
            .order_by(Achievement.sort_order, Achievement.id)
        )
        return list(self.db.scalars(stmt).all())
