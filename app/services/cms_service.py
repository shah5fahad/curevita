"""Business logic for DB-driven navigation, settings, journal links, SEO, sitemap, contact."""

import json
import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.sanitize import sanitize_html
from app.models.base import utcnow
from app.models.cms import ContactMessage, NewsItem, NewsletterSubscriber, Testimonial
from app.models.settings import JournalReference
from app.repositories.cms import CMSRepository
from app.schemas.cms import ContactMessageCreate

# Static public paths included in sitemap.xml alongside published DB pages/news.
STATIC_SITEMAP_PATHS: tuple[str, ...] = (
    "/",
    "/about",
    "/contact",
    "/laboratory",
    "/programs",
    "/publishing",
    "/journals",
    "/books",
    "/events",
    "/awards",
    "/apply",
    "/news",
    "/testimonials",
    "/collaboration",
    "/certificates/verify",
)


def _parse_setting_value(raw: str, value_type: str) -> Any:
    if value_type == "int":
        try:
            return int(raw)
        except ValueError:
            return 0
    if value_type == "bool":
        return raw.strip().lower() in ("1", "true", "yes", "on")
    if value_type == "json":
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return {}
    return raw


class CMSService:
    """Provides DB-driven navigation, SEO metadata, sitemap, journal refs, and contact flows."""

    def __init__(self, db: Session, app_settings: Settings | None = None) -> None:
        self.db = db
        self.settings = app_settings or settings
        self.repo = CMSRepository(db)

    def get_navigation_menus(self) -> dict[str, list[dict[str, Any]]]:
        """Build nested menu dictionaries keyed by menu code (`primary`, `secondary`, etc.)."""
        result: dict[str, list[dict[str, Any]]] = {}
        for menu in self.repo.list_menus_with_items():
            active_items = sorted(
                (item for item in menu.items if item.is_active),
                key=lambda x: (x.sort_order, x.id),
            )
            node_map: dict[int, dict[str, Any]] = {
                item.id: {
                    "label": item.label,
                    "url": item.url,
                    "open_in_new_tab": item.open_in_new_tab,
                    "is_cta": item.is_cta,
                    "children": [],
                }
                for item in active_items
            }
            roots: list[dict[str, Any]] = []
            for item in active_items:
                node = node_map[item.id]
                if item.parent_id is not None and item.parent_id in node_map:
                    node_map[item.parent_id]["children"].append(node)
                else:
                    roots.append(node)
            result[menu.code] = roots
        return result

    def get_public_site_settings(self) -> dict[str, Any]:
        """Return parsed public settings dictionary from SQLite."""
        data: dict[str, Any] = {}
        for row in self.repo.get_public_settings():
            data[row.key] = _parse_setting_value(row.value, row.value_type)
        data.setdefault("journals_site_url", self.settings.journals_site_url)
        data.setdefault("site_name", self.settings.app_name)
        return data

    def get_journal_links_summary(self) -> list[dict[str, str]]:
        """Return compact footer-friendly external journal link list."""
        return [
            {"code": j.code, "name": j.name, "url": j.home_url}
            for j in self.repo.list_active_journals()
        ]

    def serialize_journal(self, journal: JournalReference) -> dict[str, Any]:
        return {
            "code": journal.code,
            "name": journal.name,
            "description": journal.description,
            "links": {
                "home": journal.home_url,
                "about": journal.about_url,
                "submission": journal.submission_url,
                "author_guidelines": journal.author_guidelines_url,
                "peer_review": journal.peer_review_url,
                "current_issue": journal.current_issue_url,
                "published_articles": journal.archive_url,
                "editorial_board": journal.editorial_board_url,
            },
            "open_in_new_tab": True,
        }

    def get_active_banners(self) -> list[dict[str, Any]]:
        banners = self.repo.list_active_banners(utcnow())
        return [
            {
                "id": b.id,
                "title": b.title,
                "subtitle": b.subtitle,
                "image_url": b.image_url,
                "cta_label": b.cta_label,
                "cta_url": b.cta_url,
                "sort_order": b.sort_order,
            }
            for b in banners
        ]

    def get_published_page(self, slug: str) -> dict[str, Any] | None:
        page = self.repo.get_published_page(slug)
        if page is None:
            return None
        seo = self.get_seo_meta(
            f"/{page.slug}",
            default_title=f"{page.title} | {self.settings.app_name}",
            default_description=page.summary,
        )
        return {
            "id": page.id,
            "slug": page.slug,
            "title": page.title,
            "summary": page.summary,
            "body_html": sanitize_html(page.body_html),
            "sections": [
                {
                    "key": s.section_key,
                    "title": s.title,
                    "content": s.content_json,
                }
                for s in page.sections
                if s.is_active
            ],
            "seo": seo,
        }

    def get_seo_meta(
        self,
        path: str,
        *,
        default_title: str = "",
        default_description: str = "",
    ) -> dict[str, Any]:
        """Return DB-backed SEO/Open Graph fields merged with clean defaults."""
        row = self.repo.get_seo_by_path(path)
        site_url = self.settings.site_url.rstrip("/")
        fallback_title = default_title or self.settings.app_name
        fallback_desc = default_description or (
            "Curevita Research – research services, academic publishing, internships, "
            "conferences, awards, and innovation."
        )
        fallback_canonical = f"{site_url}{path}" if path.startswith("/") else site_url

        if row is None:
            return {
                "title": fallback_title,
                "description": fallback_desc,
                "canonical_url": fallback_canonical,
                "og_title": fallback_title,
                "og_description": fallback_desc,
                "og_image_url": "",
                "noindex": False,
            }

        title = row.meta_title or fallback_title
        desc = row.meta_description or fallback_desc
        return {
            "title": title,
            "description": desc,
            "canonical_url": row.canonical_url or fallback_canonical,
            "og_title": row.og_title or title,
            "og_description": row.og_description or desc,
            "og_image_url": row.og_image_url,
            "noindex": row.noindex,
        }

    def build_sitemap_entries(self) -> list[dict[str, str]]:
        """Build deduplicated sitemap entries from static routes, CMS pages, news & journals."""
        base = self.settings.site_url.rstrip("/")
        seen: set[str] = set()
        entries: list[dict[str, str]] = []

        def _add(path: str, lastmod: datetime | None = None) -> None:
            loc = f"{base}{path}"
            if loc in seen:
                return
            seen.add(loc)
            entry: dict[str, str] = {"loc": loc}
            if lastmod is not None:
                dt = lastmod if lastmod.tzinfo is not None else lastmod.replace(tzinfo=UTC)
                entry["lastmod"] = dt.strftime("%Y-%m-%d")
            entries.append(entry)

        for path in STATIC_SITEMAP_PATHS:
            _add(path)
        for page in self.repo.list_published_pages():
            _add(f"/{page.slug}", page.updated_at)
        for news in self.repo.list_published_news():
            _add(f"/news/{news.slug}", news.published_at or news.updated_at)
        for journal in self.repo.list_active_journals():
            _add(f"/journals/{journal.code}", journal.updated_at)
        from app.repositories.publishing import PublishingRepository

        for book in PublishingRepository(self.db).list_published_books(limit=500):
            _add(f"/books/{book.slug}", book.updated_at)
        from app.repositories.events import EventsRepository

        for ev in EventsRepository(self.db).list_public_events(limit=500):
            _add(f"/events/{ev.slug}", ev.updated_at)
        from app.repositories.awards import AwardsRepository

        for aw in AwardsRepository(self.db).list_public_awards():
            _add(f"/awards/{aw.slug}", aw.updated_at)

        return entries

    def create_contact_message(self, payload: ContactMessageCreate) -> ContactMessage | None:
        """Persist a Contact Us enquiry; silently drop submissions with honeypot filled."""
        if payload.website.strip():
            return None
        msg = ContactMessage(
            full_name=payload.full_name.strip(),
            email=payload.email.strip().lower(),
            phone=payload.phone.strip(),
            subject=payload.subject.strip(),
            message=payload.message.strip(),
            status="new",
        )
        self.repo.add_contact_message(msg)
        self.db.commit()
        self.db.refresh(msg)
        return msg

    def subscribe_newsletter(self, email: str) -> tuple[NewsletterSubscriber, bool]:
        """Subscribe or reactivate an email idempotently; returns (record, newly_created)."""
        normalized = email.strip().lower()
        existing = self.repo.get_subscriber_by_email(normalized)
        now = utcnow()
        if existing is not None:
            if existing.status != "active":
                existing.status = "active"
                existing.subscribed_at = now
                existing.unsubscribed_at = None
                self.db.commit()
            return existing, False

        sub = NewsletterSubscriber(email=normalized, status="active", subscribed_at=now)
        self.repo.add_subscriber(sub)
        self.db.commit()
        self.db.refresh(sub)
        return sub, True

    def unsubscribe_newsletter(self, email: str) -> bool:
        """Unsubscribe an email idempotently; returns True if an active record was updated."""
        normalized = email.strip().lower()
        existing = self.repo.get_subscriber_by_email(normalized)
        if existing is None or existing.status == "unsubscribed":
            return False
        existing.status = "unsubscribed"
        existing.unsubscribed_at = utcnow()
        self.db.commit()
        return True

    # --- Serialization & Page Aggregations (P01, P02, P10/P75–P76, P14) ---
    def serialize_news(self, item: NewsItem, *, include_body: bool = False) -> dict[str, Any]:
        published = item.published_at or item.created_at
        data: dict[str, Any] = {
            "id": item.id,
            "slug": item.slug,
            "title": item.title,
            "summary": item.summary,
            "category": (
                {"slug": item.category.slug, "name": item.category.name}
                if item.category is not None
                else None
            ),
            "is_featured": item.is_featured,
            "has_attachment": item.attachment_file_id is not None,
            "attachment_url": f"/news/{item.slug}/attachment" if item.attachment_file_id else "",
            "published_at": published.isoformat() if published else None,
            "published_date": published.strftime("%d %b %Y") if published else "",
        }
        if include_body:
            data["body_html"] = sanitize_html(item.body_html)
        return data

    def serialize_testimonial(self, item: Testimonial) -> dict[str, Any]:
        return {
            "id": item.id,
            "name": item.name,
            "designation": item.designation,
            "organization": item.organization,
            "category": item.category,
            "category_label": item.category.replace("_", " ").title(),
            "quote": item.quote,
            "is_featured": item.is_featured,
        }

    def list_news_paginated(
        self,
        *,
        category: str | None = None,
        q: str | None = None,
        featured: bool | None = None,
        page: int = 1,
        page_size: int = 9,
    ) -> dict[str, Any]:
        safe_page = max(1, page)
        safe_size = max(1, min(100, page_size))
        rows, total = self.repo.search_published_news(
            category_slug=category,
            q=q,
            featured=featured,
            page=safe_page,
            page_size=safe_size,
        )
        total_pages = max(1, math.ceil(total / safe_size)) if total else 1
        return {
            "items": [self.serialize_news(r) for r in rows],
            "meta": {
                "page": safe_page,
                "page_size": safe_size,
                "total": total,
                "total_pages": total_pages,
            },
        }

    def get_news_detail(self, slug: str) -> dict[str, Any] | None:
        item = self.repo.get_published_news_by_slug(slug)
        if item is None:
            return None
        return self.serialize_news(item, include_body=True)

    def get_news_categories(self) -> list[dict[str, str]]:
        return [{"slug": c.slug, "name": c.name} for c in self.repo.list_news_categories()]

    def list_testimonials(
        self,
        *,
        category: str | None = None,
        featured: bool | None = None,
    ) -> list[dict[str, Any]]:
        rows = self.repo.list_approved_testimonials(category=category, featured=featured)
        return [self.serialize_testimonial(r) for r in rows]

    def get_testimonial_categories(self) -> list[dict[str, str]]:
        return [
            {"value": cat, "label": cat.replace("_", " ").title()}
            for cat in self.repo.list_testimonial_categories()
        ]

    def get_leadership_grouped(self) -> dict[str, list[dict[str, Any]]]:
        grouped: dict[str, list[dict[str, Any]]] = {
            "founder": [],
            "executive_board": [],
            "national_advisory": [],
            "international_advisory": [],
        }
        for member in self.repo.list_active_leadership():
            grouped.setdefault(member.group_type, []).append(
                {
                    "id": member.id,
                    "name": member.name,
                    "role_title": member.role_title,
                    "affiliation": member.affiliation,
                    "bio": member.bio,
                    "photo_url": member.photo_url,
                }
            )
        return grouped

    def get_achievements(self) -> list[dict[str, Any]]:
        return [
            {
                "id": a.id,
                "title": a.title,
                "metric_value": a.metric_value,
                "description": a.description,
                "year": a.year,
            }
            for a in self.repo.list_active_achievements()
        ]

    def get_home_data(self) -> dict[str, Any]:
        """Aggregate homepage sections (events stay ready for Phase 4)."""
        from app.services.events_service import EventsService
        from app.services.publishing_service import PublishingService

        journals = [
            self.serialize_journal(j) for j in self.repo.list_active_journals() if j.is_featured
        ]
        news_data = self.list_news_paginated(page=1, page_size=4)
        testimonials = self.list_testimonials(featured=True)[:4]
        public_settings = self.get_public_site_settings()
        latest_books = PublishingService(self.db, app_settings=self.settings).list_books(limit=4)
        upcoming_events = EventsService(self.db, app_settings=self.settings).list_events(
            status="upcoming", limit=4
        )
        return {
            "banners": self.get_active_banners(),
            "featured_journals": journals,
            "latest_books": latest_books,
            "upcoming_events": upcoming_events,
            "latest_news": news_data["items"],
            "featured_testimonials": testimonials,
            "achievements": self.get_achievements()[:4],
            "social_links": public_settings.get("social_links", {}),
        }
