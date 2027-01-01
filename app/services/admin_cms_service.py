"""Business logic for basic Admin CMS management screens (ADM02, ADM04–ADM06, ADM18, ADM24)."""

import csv
import io
import json
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.sanitize import sanitize_html
from app.models.base import utcnow
from app.models.cms import (
    Banner,
    ContactMessage,
    LeadershipMember,
    Menu,
    MenuItem,
    NewsCategory,
    NewsItem,
    NewsletterSubscriber,
    Page,
    PageSection,
    SEOMeta,
    Testimonial,
)
from app.models.collaboration import CollaborationEnquiry
from app.models.education import Program, ProgramApplication
from app.models.identity import User
from app.models.laboratory import LabEnquiry
from app.models.settings import JournalReference
from app.services.admin_crud import (
    PaginatedResult,
    apply_search,
    apply_sort,
    change_status_with_audit,
    paginate_query,
)
from app.services.audit_service import AuditService

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_SAFE_URL_RE = re.compile(r"^(https://|http://|mailto:|tel:|/|#)", re.IGNORECASE)

VALID_PAGE_STATUSES = ("draft", "published")
VALID_NEWS_STATUSES = ("draft", "published")
VALID_TESTIMONIAL_STATUSES = ("pending", "approved", "rejected")
VALID_CONTACT_STATUSES = ("new", "in_progress", "resolved", "closed")
VALID_SUBSCRIBER_STATUSES = ("active", "unsubscribed")


def _slugify(value: str, fallback: str = "item") -> str:
    slug = _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")
    return slug[:150] or fallback


def _safe_url(value: str, *, allow_empty: bool = True) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        if allow_empty:
            return ""
        raise BadRequestError("A valid URL is required.")
    if not _SAFE_URL_RE.match(cleaned):
        raise BadRequestError("URL must start with '/', '#', 'http://', 'https://', or 'mailto:'.")
    return cleaned[:500]


def _csv_safe(value: Any) -> str:
    text_val = "" if value is None else str(value)
    if text_val and text_val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text_val}"
    return text_val


class AdminCMSService:
    """Provides CRUD operations and audit logging for basic Admin CMS screens."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    def _log(
        self,
        actor: User,
        action: str,
        entity_type: str,
        entity_id: int | str,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.audit.record(
            action=action,
            actor=actor,
            entity_type=entity_type,
            entity_id=int(entity_id),
            change_summary=metadata,
            commit=False,
        )

    # --- Dashboard (ADM02) ---
    def get_dashboard_stats(self) -> dict[str, int]:
        def _count(stmt: Any) -> int:
            return int(self.db.scalar(stmt) or 0)

        return {
            "pages_published": _count(
                select(func.count(Page.id)).where(
                    Page.status == "published", Page.deleted_at.is_(None)
                )
            ),
            "banners_active": _count(
                select(func.count(Banner.id)).where(
                    Banner.is_active.is_(True), Banner.deleted_at.is_(None)
                )
            ),
            "news_published": _count(
                select(func.count(NewsItem.id)).where(
                    NewsItem.status == "published", NewsItem.deleted_at.is_(None)
                )
            ),
            "news_draft": _count(
                select(func.count(NewsItem.id)).where(
                    NewsItem.status == "draft", NewsItem.deleted_at.is_(None)
                )
            ),
            "testimonials_pending": _count(
                select(func.count(Testimonial.id)).where(
                    Testimonial.status == "pending", Testimonial.deleted_at.is_(None)
                )
            ),
            "testimonials_approved": _count(
                select(func.count(Testimonial.id)).where(
                    Testimonial.status == "approved", Testimonial.deleted_at.is_(None)
                )
            ),
            "contact_new": _count(
                select(func.count(ContactMessage.id)).where(
                    ContactMessage.status == "new", ContactMessage.deleted_at.is_(None)
                )
            ),
            "newsletter_active": _count(
                select(func.count(NewsletterSubscriber.id)).where(
                    NewsletterSubscriber.status == "active"
                )
            ),
            "programs_open": _count(
                select(func.count(Program.id)).where(
                    Program.status == "open", Program.deleted_at.is_(None)
                )
            ),
            "lab_enquiries": _count(
                select(func.count(LabEnquiry.id)).where(LabEnquiry.deleted_at.is_(None))
            ),
            "program_applications": _count(
                select(func.count(ProgramApplication.id)).where(
                    ProgramApplication.deleted_at.is_(None)
                )
            ),
            "collaboration_enquiries": _count(
                select(func.count(CollaborationEnquiry.id)).where(
                    CollaborationEnquiry.deleted_at.is_(None)
                )
            ),
        }

    # --- CMS Pages (ADM04) ---
    def list_pages(self) -> list[Page]:
        stmt = select(Page).where(Page.deleted_at.is_(None)).order_by(Page.slug)
        return list(self.db.scalars(stmt).all())

    def list_pages_paginated(
        self,
        *,
        q: str = "",
        status: str = "",
        sort: str = "slug",
        page: int = 1,
        per_page: int = 20,
    ) -> PaginatedResult:
        stmt = select(Page).options(selectinload(Page.sections)).where(Page.deleted_at.is_(None))
        if status and status in VALID_PAGE_STATUSES:
            stmt = stmt.where(Page.status == status)
        stmt = apply_search(stmt, q, (Page.title, Page.slug, Page.summary))
        stmt = apply_sort(
            stmt,
            sort,
            {
                "slug": (Page.slug.asc(), Page.id.asc()),
                "title": (func.lower(Page.title).asc(), Page.id.asc()),
                "newest": (Page.created_at.desc(), Page.id.desc()),
                "oldest": (Page.created_at.asc(), Page.id.asc()),
            },
            default_key="slug",
        )
        return paginate_query(self.db, stmt, page=page, per_page=per_page)

    def set_page_status(self, actor: User, page_id: int, status: str) -> Page:
        row = self.get_page(page_id)
        if status == "published" and row.published_at is None:
            row.published_at = utcnow()
        change_status_with_audit(
            self.db,
            actor=actor,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_PAGE_STATUSES,
            entity_type="page",
            action="cms.page.status",
            extra_summary={"slug": row.slug},
        )
        return row

    def export_pages_csv(self, actor: User, *, q: str = "", status: str = "") -> str:
        stmt = select(Page).where(Page.deleted_at.is_(None)).order_by(Page.slug.asc())
        if status and status in VALID_PAGE_STATUSES:
            stmt = stmt.where(Page.status == status)
        stmt = apply_search(stmt, q, (Page.title, Page.slug, Page.summary))
        rows = list(self.db.scalars(stmt).all())
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "slug", "title", "status", "summary", "published_at", "updated_at"])
        for r in rows:
            writer.writerow(
                [
                    _csv_safe(r.id),
                    _csv_safe(r.slug),
                    _csv_safe(r.title),
                    _csv_safe(r.status),
                    _csv_safe(r.summary),
                    _csv_safe(r.published_at.isoformat() if r.published_at else ""),
                    _csv_safe(r.updated_at.isoformat() if r.updated_at else ""),
                ]
            )
        self.audit.record(
            action="cms.page.export",
            actor=actor,
            entity_type="page",
            change_summary={"count": len(rows), "q": q, "status": status},
            commit=True,
        )
        return buf.getvalue()

    def get_page(self, page_id: int) -> Page:
        row = self.db.scalar(select(Page).where(Page.id == page_id, Page.deleted_at.is_(None)))
        if row is None:
            raise NotFoundError("Page not found.")
        return row

    def save_page(
        self,
        actor: User,
        *,
        page_id: int | None = None,
        title: str,
        slug: str,
        summary: str = "",
        body_html: str = "",
        status: str = "draft",
    ) -> Page:
        clean_title = title.strip()
        if len(clean_title) < 2:
            raise BadRequestError("Page title must be at least 2 characters.")
        clean_slug = _slugify(slug or clean_title, fallback="page")
        if status not in VALID_PAGE_STATUSES:
            raise BadRequestError("Invalid page status.")

        dup_stmt = select(Page).where(Page.slug == clean_slug)
        if page_id is not None:
            dup_stmt = dup_stmt.where(Page.id != page_id)
        if self.db.scalar(dup_stmt) is not None:
            raise ConflictError(f"A page with slug '{clean_slug}' already exists.")

        sanitized_body = sanitize_html(body_html)
        if page_id is None:
            row = Page(
                slug=clean_slug,
                title=clean_title[:200],
                summary=summary.strip(),
                body_html=sanitized_body,
                status=status,
                published_at=utcnow() if status == "published" else None,
            )
            self.db.add(row)
            self.db.flush()
            self._log(actor, "cms.page.create", "page", row.id, metadata={"slug": row.slug})
        else:
            row = self.get_page(page_id)
            row.slug = clean_slug
            row.title = clean_title[:200]
            row.summary = summary.strip()
            row.body_html = sanitized_body
            if status == "published" and row.published_at is None:
                row.published_at = utcnow()
            row.status = status
            self._log(actor, "cms.page.update", "page", row.id, metadata={"slug": row.slug})

        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_page(self, actor: User, page_id: int) -> None:
        row = self.get_page(page_id)
        row.soft_delete()
        self._log(actor, "cms.page.delete", "page", row.id, metadata={"slug": row.slug})
        self.db.commit()

    # --- CMS Page Sections (ADM04) ---
    def list_page_sections(self, page_id: int) -> list[PageSection]:
        self.get_page(page_id)
        stmt = (
            select(PageSection)
            .where(PageSection.page_id == page_id)
            .order_by(PageSection.sort_order.asc(), PageSection.id.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_page_section(self, section_id: int) -> PageSection:
        row = self.db.scalar(select(PageSection).where(PageSection.id == section_id))
        if row is None:
            raise NotFoundError("Page section not found.")
        return row

    def save_page_section(
        self,
        actor: User,
        *,
        page_id: int,
        section_id: int | None = None,
        section_key: str,
        title: str = "",
        content_json: str | dict[str, Any] = "{}",
        sort_order: int = 0,
        is_active: bool = True,
    ) -> PageSection:
        self.get_page(page_id)
        clean_key = _slugify(section_key, fallback="section").replace("-", "_")[:100]
        if isinstance(content_json, dict):
            parsed_content: dict[str, Any] = content_json
        else:
            raw_json = (content_json or "").strip() or "{}"
            try:
                loaded = json.loads(raw_json)
            except json.JSONDecodeError as exc:
                raise BadRequestError("Section content must be valid JSON.") from exc
            if not isinstance(loaded, dict):
                raise BadRequestError("Section content JSON must be an object.")
            parsed_content = loaded

        # Sanitize any HTML-bearing string keys inside structured content.
        for k, v in list(parsed_content.items()):
            if isinstance(v, str) and ("html" in k.lower() or "body" in k.lower()):
                parsed_content[k] = sanitize_html(v)

        dup_stmt = select(PageSection).where(
            PageSection.page_id == page_id, PageSection.section_key == clean_key
        )
        if section_id is not None:
            dup_stmt = dup_stmt.where(PageSection.id != section_id)
        if self.db.scalar(dup_stmt) is not None:
            raise ConflictError(f"Section key '{clean_key}' already exists on this page.")

        if section_id is None:
            row = PageSection(
                page_id=page_id,
                section_key=clean_key,
                title=title.strip()[:200],
                content_json=parsed_content,
                sort_order=sort_order,
                is_active=is_active,
            )
            self.db.add(row)
            self.db.flush()
            self._log(
                actor,
                "cms.page_section.create",
                "page_section",
                row.id,
                metadata={"page_id": page_id, "section_key": clean_key},
            )
        else:
            row = self.get_page_section(section_id)
            if row.page_id != page_id:
                raise NotFoundError("Page section not found on this page.")
            row.section_key = clean_key
            row.title = title.strip()[:200]
            row.content_json = parsed_content
            row.sort_order = sort_order
            row.is_active = is_active
            self._log(
                actor,
                "cms.page_section.update",
                "page_section",
                row.id,
                metadata={"page_id": page_id, "section_key": clean_key},
            )
        self.db.commit()
        self.db.refresh(row)
        return row

    def toggle_page_section(self, actor: User, section_id: int) -> PageSection:
        row = self.get_page_section(section_id)
        row.is_active = not row.is_active
        self._log(
            actor,
            "cms.page_section.toggle",
            "page_section",
            row.id,
            metadata={"is_active": row.is_active},
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_page_section(self, actor: User, section_id: int) -> PageSection:
        row = self.get_page_section(section_id)
        self._log(
            actor,
            "cms.page_section.delete",
            "page_section",
            row.id,
            metadata={"page_id": row.page_id, "section_key": row.section_key},
        )
        self.db.delete(row)
        self.db.commit()
        return row

    # --- SEO Meta (ADM04) ---
    def list_seo_meta(self) -> list[SEOMeta]:
        return list(
            self.db.scalars(
                select(SEOMeta).where(SEOMeta.path.is_not(None)).order_by(SEOMeta.path)
            ).all()
        )

    def get_seo_meta_by_id(self, seo_id: int) -> SEOMeta:
        row = self.db.scalar(select(SEOMeta).where(SEOMeta.id == seo_id))
        if row is None:
            raise NotFoundError("SEO metadata entry not found.")
        return row

    def save_seo_meta(
        self,
        actor: User,
        *,
        seo_id: int | None = None,
        path: str,
        meta_title: str = "",
        meta_description: str = "",
        canonical_url: str = "",
        og_title: str = "",
        og_description: str = "",
        og_image_url: str = "",
        noindex: bool = False,
    ) -> SEOMeta:
        clean_path = (path or "").strip()
        if not clean_path.startswith("/"):
            raise BadRequestError("SEO path must start with '/'.")
        clean_path = clean_path[:255]
        safe_canonical = _safe_url(canonical_url)
        safe_og_image = _safe_url(og_image_url)

        dup_stmt = select(SEOMeta).where(SEOMeta.path == clean_path)
        if seo_id is not None:
            dup_stmt = dup_stmt.where(SEOMeta.id != seo_id)
        existing_by_path = self.db.scalar(dup_stmt)

        if seo_id is None and existing_by_path is None:
            row = SEOMeta(
                entity_type="path",
                path=clean_path,
                meta_title=meta_title.strip()[:200],
                meta_description=meta_description.strip()[:320],
                canonical_url=safe_canonical,
                og_title=og_title.strip()[:200],
                og_description=og_description.strip()[:320],
                og_image_url=safe_og_image,
                noindex=noindex,
            )
            self.db.add(row)
            self.db.flush()
            self._log(actor, "cms.seo.create", "seo_meta", row.id, metadata={"path": clean_path})
        else:
            row = self.get_seo_meta_by_id(seo_id) if seo_id is not None else existing_by_path
            assert row is not None
            row.path = clean_path
            row.meta_title = meta_title.strip()[:200]
            row.meta_description = meta_description.strip()[:320]
            row.canonical_url = safe_canonical
            row.og_title = og_title.strip()[:200]
            row.og_description = og_description.strip()[:320]
            row.og_image_url = safe_og_image
            row.noindex = noindex
            self._log(actor, "cms.seo.update", "seo_meta", row.id, metadata={"path": clean_path})
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_seo_meta(self, actor: User, seo_id: int) -> None:
        row = self.get_seo_meta_by_id(seo_id)
        self._log(actor, "cms.seo.delete", "seo_meta", row.id, metadata={"path": row.path})
        self.db.delete(row)
        self.db.commit()

    # --- Navigation Menus (ADM04) ---
    def get_founder_member(self) -> LeadershipMember | None:
        return self.db.scalar(
            select(LeadershipMember)
            .where(LeadershipMember.group_type == "founder", LeadershipMember.is_active.is_(True))
            .order_by(LeadershipMember.sort_order, LeadershipMember.id)
        )

    def update_founder_photo(self, actor: User, *, photo_url: str) -> LeadershipMember:
        clean_url = _safe_url(photo_url, allow_empty=True)
        member = self.get_founder_member()
        if member is None:
            member = LeadershipMember(
                group_type="founder",
                name="Dr KP Jaiswal",
                role_title="Founder",
                affiliation="Curevita Research Innovative Autonomous Organization (CRIAO), Bhopal, India",
                bio=(
                    "Bridging the gap between academic theory and industrial application, "
                    "he leads CRIAO to advance autonomous scientific research and translational "
                    "technology business."
                ),
                photo_url=clean_url,
                sort_order=1,
                is_active=True,
            )
            self.db.add(member)
            self.db.flush()
            action = "admin.leadership.founder_create"
        else:
            member.photo_url = clean_url
            action = "admin.leadership.founder_photo"
        self._log(
            actor,
            action,
            "leadership_member",
            member.id,
            metadata={"photo_url": clean_url},
        )
        self.db.commit()
        self.db.refresh(member)
        return member

    def list_menus(self) -> list[Menu]:
        stmt = select(Menu).options(selectinload(Menu.items)).order_by(Menu.code)
        return list(self.db.scalars(stmt).all())

    def add_menu_item(
        self,
        actor: User,
        *,
        menu_id: int,
        label: str,
        url: str,
        sort_order: int = 0,
        open_in_new_tab: bool = False,
        is_cta: bool = False,
    ) -> MenuItem:
        menu = self.db.scalar(select(Menu).where(Menu.id == menu_id))
        if menu is None:
            raise NotFoundError("Menu not found.")
        clean_label = label.strip()
        if not clean_label:
            raise BadRequestError("Menu label is required.")
        safe_link = _safe_url(url, allow_empty=False)
        item = MenuItem(
            menu_id=menu.id,
            label=clean_label[:100],
            url=safe_link,
            sort_order=sort_order,
            open_in_new_tab=open_in_new_tab,
            is_cta=is_cta,
            is_active=True,
        )
        self.db.add(item)
        self.db.flush()
        self._log(
            actor,
            "cms.menu_item.create",
            "menu_item",
            item.id,
            metadata={"menu": menu.code, "label": item.label},
        )
        self.db.commit()
        return item

    def get_menu_item(self, item_id: int) -> MenuItem:
        item = self.db.scalar(select(MenuItem).where(MenuItem.id == item_id))
        if item is None:
            raise NotFoundError("Menu item not found.")
        return item

    def update_menu_item(
        self,
        actor: User,
        item_id: int,
        *,
        label: str,
        url: str,
        sort_order: int = 0,
        open_in_new_tab: bool = False,
        is_cta: bool = False,
        is_active: bool = True,
    ) -> MenuItem:
        item = self.get_menu_item(item_id)
        clean_label = label.strip()
        if not clean_label:
            raise BadRequestError("Menu label is required.")
        item.label = clean_label[:100]
        item.url = _safe_url(url, allow_empty=False)
        item.sort_order = sort_order
        item.open_in_new_tab = open_in_new_tab
        item.is_cta = is_cta
        item.is_active = is_active
        self._log(
            actor,
            "cms.menu_item.update",
            "menu_item",
            item.id,
            metadata={"label": item.label, "url": item.url},
        )
        self.db.commit()
        self.db.refresh(item)
        return item

    def toggle_menu_item(self, actor: User, item_id: int) -> MenuItem:
        item = self.get_menu_item(item_id)
        item.is_active = not item.is_active
        self._log(
            actor,
            "cms.menu_item.toggle",
            "menu_item",
            item.id,
            metadata={"is_active": item.is_active},
        )
        self.db.commit()
        return item

    def delete_menu_item(self, actor: User, item_id: int) -> None:
        item = self.db.scalar(select(MenuItem).where(MenuItem.id == item_id))
        if item is None:
            raise NotFoundError("Menu item not found.")
        self._log(
            actor, "cms.menu_item.delete", "menu_item", item.id, metadata={"label": item.label}
        )
        self.db.delete(item)
        self.db.commit()

    # --- Banners (ADM05) ---
    def list_banners(self, *, q: str = "", status: str = "") -> list[Banner]:
        stmt = select(Banner).where(Banner.deleted_at.is_(None))
        if status == "active":
            stmt = stmt.where(Banner.is_active.is_(True))
        elif status == "hidden":
            stmt = stmt.where(Banner.is_active.is_(False))
        stmt = apply_search(stmt, q, (Banner.title, Banner.subtitle, Banner.cta_label))
        stmt = stmt.order_by(Banner.sort_order, Banner.id.desc())
        return list(self.db.scalars(stmt).all())

    def export_banners_csv(self, actor: User, *, q: str = "", status: str = "") -> str:
        rows = self.list_banners(q=q, status=status)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "title",
                "cta_label",
                "cta_url",
                "sort_order",
                "is_active",
                "starts_at",
                "ends_at",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    _csv_safe(r.id),
                    _csv_safe(r.title),
                    _csv_safe(r.cta_label),
                    _csv_safe(r.cta_url),
                    _csv_safe(r.sort_order),
                    _csv_safe("active" if r.is_active else "hidden"),
                    _csv_safe(r.starts_at.isoformat() if r.starts_at else ""),
                    _csv_safe(r.ends_at.isoformat() if r.ends_at else ""),
                ]
            )
        self._log(actor, "cms.banner.export", "banner", 0, metadata={"count": len(rows)})
        self.db.commit()
        return buf.getvalue()

    def get_banner(self, banner_id: int) -> Banner:
        row = self.db.scalar(
            select(Banner).where(Banner.id == banner_id, Banner.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("Banner not found.")
        return row

    @staticmethod
    def _parse_optional_dt(raw: str | datetime | None) -> datetime | None:
        if raw is None:
            return None
        if isinstance(raw, datetime):
            return raw if raw.tzinfo is not None else raw.replace(tzinfo=UTC)
        cleaned = raw.strip()
        if not cleaned:
            return None
        try:
            dt = datetime.fromisoformat(cleaned)
        except ValueError as exc:
            raise BadRequestError("Invalid schedule date/time format.") from exc
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)

    def save_banner(
        self,
        actor: User,
        *,
        banner_id: int | None = None,
        title: str,
        subtitle: str = "",
        image_url: str = "",
        cta_label: str = "",
        cta_url: str = "",
        sort_order: int = 0,
        starts_at: str | datetime | None = None,
        ends_at: str | datetime | None = None,
        is_active: bool = True,
    ) -> Banner:
        clean_title = title.strip()
        if len(clean_title) < 2:
            raise BadRequestError("Banner title must be at least 2 characters.")
        safe_image = _safe_url(image_url)
        safe_cta = _safe_url(cta_url)
        parsed_start = self._parse_optional_dt(starts_at)
        parsed_end = self._parse_optional_dt(ends_at)
        if parsed_start and parsed_end and parsed_end < parsed_start:
            raise BadRequestError("Banner end date/time cannot be before start date/time.")

        if banner_id is None:
            row = Banner(
                title=clean_title[:200],
                subtitle=subtitle.strip(),
                image_url=safe_image,
                cta_label=cta_label.strip()[:80],
                cta_url=safe_cta,
                sort_order=sort_order,
                starts_at=parsed_start,
                ends_at=parsed_end,
                is_active=is_active,
            )
            self.db.add(row)
            self.db.flush()
            self._log(actor, "cms.banner.create", "banner", row.id, metadata={"title": row.title})
        else:
            row = self.get_banner(banner_id)
            row.title = clean_title[:200]
            row.subtitle = subtitle.strip()
            row.image_url = safe_image
            row.cta_label = cta_label.strip()[:80]
            row.cta_url = safe_cta
            row.sort_order = sort_order
            row.starts_at = parsed_start
            row.ends_at = parsed_end
            row.is_active = is_active
            self._log(actor, "cms.banner.update", "banner", row.id, metadata={"title": row.title})

        self.db.commit()
        self.db.refresh(row)
        return row

    def toggle_banner(self, actor: User, banner_id: int) -> Banner:
        row = self.get_banner(banner_id)
        row.is_active = not row.is_active
        self._log(
            actor, "cms.banner.toggle", "banner", row.id, metadata={"is_active": row.is_active}
        )
        self.db.commit()
        return row

    def delete_banner(self, actor: User, banner_id: int) -> None:
        row = self.get_banner(banner_id)
        row.soft_delete()
        self._log(actor, "cms.banner.delete", "banner", row.id, metadata={"title": row.title})
        self.db.commit()

    # --- News & Categories (ADM06) ---
    def list_news_categories(self) -> list[NewsCategory]:
        return list(
            self.db.scalars(
                select(NewsCategory).order_by(NewsCategory.sort_order, NewsCategory.name)
            ).all()
        )

    def create_news_category(self, actor: User, *, name: str, slug: str = "") -> NewsCategory:
        clean_name = name.strip()
        if len(clean_name) < 2:
            raise BadRequestError("Category name must be at least 2 characters.")
        clean_slug = _slugify(slug or clean_name, fallback="category")[:80]
        if self.db.scalar(select(NewsCategory).where(NewsCategory.slug == clean_slug)) is not None:
            raise ConflictError(f"Category '{clean_slug}' already exists.")
        cat = NewsCategory(name=clean_name[:120], slug=clean_slug)
        self.db.add(cat)
        self.db.flush()
        self._log(
            actor, "cms.news_category.create", "news_category", cat.id, metadata={"slug": cat.slug}
        )
        self.db.commit()
        return cat

    def list_news(
        self,
        *,
        status: str | None = None,
        q: str = "",
        category_id: int | None = None,
    ) -> list[NewsItem]:
        stmt = (
            select(NewsItem)
            .options(selectinload(NewsItem.category))
            .where(NewsItem.deleted_at.is_(None))
        )
        if status and status in VALID_NEWS_STATUSES:
            stmt = stmt.where(NewsItem.status == status)
        if category_id is not None:
            stmt = stmt.where(NewsItem.category_id == category_id)
        stmt = apply_search(stmt, q, (NewsItem.title, NewsItem.slug, NewsItem.summary))
        stmt = stmt.order_by(NewsItem.created_at.desc(), NewsItem.id.desc())
        return list(self.db.scalars(stmt).all())

    def toggle_news_featured(self, actor: User, news_id: int) -> NewsItem:
        row = self.get_news(news_id)
        row.is_featured = not row.is_featured
        self._log(
            actor,
            "cms.news.feature",
            "news",
            row.id,
            metadata={"is_featured": row.is_featured},
        )
        self.db.commit()
        return row

    def export_news_csv(
        self,
        actor: User,
        *,
        status: str | None = None,
        q: str = "",
        category_id: int | None = None,
    ) -> str:
        rows = self.list_news(status=status, q=q, category_id=category_id)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            ["id", "slug", "title", "category", "status", "is_featured", "published_at"]
        )
        for r in rows:
            writer.writerow(
                [
                    _csv_safe(r.id),
                    _csv_safe(r.slug),
                    _csv_safe(r.title),
                    _csv_safe(r.category.name if r.category else ""),
                    _csv_safe(r.status),
                    _csv_safe("yes" if r.is_featured else "no"),
                    _csv_safe(r.published_at.isoformat() if r.published_at else ""),
                ]
            )
        self._log(actor, "cms.news.export", "news", 0, metadata={"count": len(rows)})
        self.db.commit()
        return buf.getvalue()

    def get_news(self, news_id: int) -> NewsItem:
        row = self.db.scalar(
            select(NewsItem)
            .options(selectinload(NewsItem.category))
            .where(NewsItem.id == news_id, NewsItem.deleted_at.is_(None))
        )
        if row is None:
            raise NotFoundError("News item not found.")
        return row

    def save_news(
        self,
        actor: User,
        *,
        news_id: int | None = None,
        title: str,
        slug: str = "",
        category_id: int | None = None,
        summary: str = "",
        body_html: str = "",
        status: str = "draft",
        is_featured: bool = False,
    ) -> NewsItem:
        clean_title = title.strip()
        if len(clean_title) < 3:
            raise BadRequestError("News title must be at least 3 characters.")
        clean_slug = _slugify(slug or clean_title, fallback="news")[:180]
        if status not in VALID_NEWS_STATUSES:
            raise BadRequestError("Invalid news status.")
        if category_id is not None and (
            self.db.scalar(select(NewsCategory).where(NewsCategory.id == category_id)) is None
        ):
            category_id = None

        dup_stmt = select(NewsItem).where(NewsItem.slug == clean_slug)
        if news_id is not None:
            dup_stmt = dup_stmt.where(NewsItem.id != news_id)
        if self.db.scalar(dup_stmt) is not None:
            raise ConflictError(f"A news item with slug '{clean_slug}' already exists.")

        sanitized_body = sanitize_html(body_html)
        if news_id is None:
            row = NewsItem(
                slug=clean_slug,
                title=clean_title[:250],
                category_id=category_id,
                summary=summary.strip(),
                body_html=sanitized_body,
                status=status,
                is_featured=is_featured,
                published_at=utcnow() if status == "published" else None,
                author_id=actor.id,
            )
            self.db.add(row)
            self.db.flush()
            self._log(actor, "cms.news.create", "news", row.id, metadata={"slug": row.slug})
        else:
            row = self.get_news(news_id)
            row.slug = clean_slug
            row.title = clean_title[:250]
            row.category_id = category_id
            row.summary = summary.strip()
            row.body_html = sanitized_body
            row.is_featured = is_featured
            if status == "published" and row.published_at is None:
                row.published_at = utcnow()
            row.status = status
            self._log(actor, "cms.news.update", "news", row.id, metadata={"slug": row.slug})

        self.db.commit()
        self.db.refresh(row)
        return row

    def toggle_news_status(self, actor: User, news_id: int) -> NewsItem:
        row = self.get_news(news_id)
        if row.status == "published":
            row.status = "draft"
        else:
            row.status = "published"
            if row.published_at is None:
                row.published_at = utcnow()
        self._log(actor, "cms.news.status", "news", row.id, metadata={"status": row.status})
        self.db.commit()
        return row

    def delete_news(self, actor: User, news_id: int) -> None:
        row = self.get_news(news_id)
        row.soft_delete()
        self._log(actor, "cms.news.delete", "news", row.id, metadata={"slug": row.slug})
        self.db.commit()

    # --- Testimonials (ADM18) ---
    def list_testimonials(
        self,
        *,
        status: str | None = None,
        q: str = "",
        category: str = "",
    ) -> list[Testimonial]:
        stmt = select(Testimonial).where(Testimonial.deleted_at.is_(None))
        if status and status in VALID_TESTIMONIAL_STATUSES:
            stmt = stmt.where(Testimonial.status == status)
        if category and category.strip():
            stmt = stmt.where(Testimonial.category == category.strip())
        stmt = apply_search(
            stmt, q, (Testimonial.name, Testimonial.organization, Testimonial.quote)
        )
        stmt = stmt.order_by(Testimonial.sort_order, Testimonial.id.desc())
        return list(self.db.scalars(stmt).all())

    def toggle_testimonial_featured(self, actor: User, testimonial_id: int) -> Testimonial:
        row = self.get_testimonial(testimonial_id)
        row.is_featured = not row.is_featured
        self._log(
            actor,
            "cms.testimonial.feature",
            "testimonial",
            row.id,
            metadata={"is_featured": row.is_featured},
        )
        self.db.commit()
        return row

    def export_testimonials_csv(
        self,
        actor: User,
        *,
        status: str | None = None,
        q: str = "",
        category: str = "",
    ) -> str:
        rows = self.list_testimonials(status=status, q=q, category=category)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "name",
                "designation",
                "organization",
                "category",
                "status",
                "is_featured",
                "quote",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    _csv_safe(r.id),
                    _csv_safe(r.name),
                    _csv_safe(r.designation),
                    _csv_safe(r.organization),
                    _csv_safe(r.category),
                    _csv_safe(r.status),
                    _csv_safe("yes" if r.is_featured else "no"),
                    _csv_safe(r.quote),
                ]
            )
        self._log(actor, "cms.testimonial.export", "testimonial", 0, metadata={"count": len(rows)})
        self.db.commit()
        return buf.getvalue()

    def get_testimonial(self, testimonial_id: int) -> Testimonial:
        row = self.db.scalar(
            select(Testimonial).where(
                Testimonial.id == testimonial_id, Testimonial.deleted_at.is_(None)
            )
        )
        if row is None:
            raise NotFoundError("Testimonial not found.")
        return row

    def save_testimonial(
        self,
        actor: User,
        *,
        testimonial_id: int | None = None,
        name: str,
        designation: str = "",
        organization: str = "",
        category: str = "academic_publishing",
        quote: str,
        status: str = "approved",
        is_featured: bool = False,
        sort_order: int = 0,
    ) -> Testimonial:
        if len(name.strip()) < 2 or len(quote.strip()) < 10:
            raise BadRequestError("Name and a quote (min 10 chars) are required.")
        if status not in VALID_TESTIMONIAL_STATUSES:
            raise BadRequestError("Invalid testimonial status.")
        clean_category = _slugify(category or "general", fallback="general").replace("-", "_")[:60]

        if testimonial_id is None:
            row = Testimonial(
                name=name.strip()[:150],
                designation=designation.strip()[:150],
                organization=organization.strip()[:200],
                category=clean_category,
                quote=quote.strip(),
                status=status,
                is_featured=is_featured,
                sort_order=sort_order,
            )
            self.db.add(row)
            self.db.flush()
            self._log(actor, "cms.testimonial.create", "testimonial", row.id)
        else:
            row = self.get_testimonial(testimonial_id)
            row.name = name.strip()[:150]
            row.designation = designation.strip()[:150]
            row.organization = organization.strip()[:200]
            row.category = clean_category
            row.quote = quote.strip()
            row.status = status
            row.is_featured = is_featured
            row.sort_order = sort_order
            self._log(actor, "cms.testimonial.update", "testimonial", row.id)

        self.db.commit()
        self.db.refresh(row)
        return row

    def update_testimonial_status(
        self, actor: User, testimonial_id: int, status: str
    ) -> Testimonial:
        if status not in VALID_TESTIMONIAL_STATUSES:
            raise BadRequestError("Invalid testimonial status.")
        row = self.get_testimonial(testimonial_id)
        row.status = status
        self._log(
            actor,
            "cms.testimonial.status",
            "testimonial",
            row.id,
            metadata={"status": status},
        )
        self.db.commit()
        return row

    def delete_testimonial(self, actor: User, testimonial_id: int) -> None:
        row = self.get_testimonial(testimonial_id)
        row.soft_delete()
        self._log(actor, "cms.testimonial.delete", "testimonial", row.id)
        self.db.commit()

    # --- Contact Messages (ADM24) ---
    def list_contact_messages(
        self,
        *,
        status: str | None = None,
        q: str = "",
    ) -> list[ContactMessage]:
        stmt = select(ContactMessage).where(ContactMessage.deleted_at.is_(None))
        if status and status in VALID_CONTACT_STATUSES:
            stmt = stmt.where(ContactMessage.status == status)
        stmt = apply_search(
            stmt,
            q,
            (
                ContactMessage.full_name,
                ContactMessage.email,
                ContactMessage.subject,
                ContactMessage.message,
            ),
        )
        stmt = stmt.order_by(ContactMessage.created_at.desc(), ContactMessage.id.desc())
        return list(self.db.scalars(stmt).all())

    def export_contact_csv(self, actor: User, *, status: str | None = None, q: str = "") -> str:
        rows = self.list_contact_messages(status=status, q=q)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            ["id", "full_name", "email", "phone", "subject", "status", "notes", "created_at"]
        )
        for r in rows:
            writer.writerow(
                [
                    _csv_safe(r.id),
                    _csv_safe(r.full_name),
                    _csv_safe(r.email),
                    _csv_safe(r.phone),
                    _csv_safe(r.subject),
                    _csv_safe(r.status),
                    _csv_safe(r.notes),
                    _csv_safe(r.created_at.isoformat() if r.created_at else ""),
                ]
            )
        self._log(actor, "cms.contact.export", "contact_message", 0, metadata={"count": len(rows)})
        self.db.commit()
        return buf.getvalue()

    def get_contact_message(self, message_id: int) -> ContactMessage:
        row = self.db.scalar(
            select(ContactMessage).where(
                ContactMessage.id == message_id, ContactMessage.deleted_at.is_(None)
            )
        )
        if row is None:
            raise NotFoundError("Contact message not found.")
        return row

    def update_contact_message(
        self,
        actor: User,
        message_id: int,
        *,
        status: str,
        notes: str = "",
    ) -> ContactMessage:
        if status not in VALID_CONTACT_STATUSES:
            raise BadRequestError("Invalid contact message status.")
        row = self.get_contact_message(message_id)
        row.status = status
        row.notes = notes.strip()
        row.handled_by = actor.id
        self._log(
            actor,
            "cms.contact.update",
            "contact_message",
            row.id,
            metadata={"status": status},
        )
        self.db.commit()
        return row

    def delete_contact_message(self, actor: User, message_id: int) -> None:
        row = self.get_contact_message(message_id)
        row.soft_delete()
        self._log(actor, "cms.contact.delete", "contact_message", row.id)
        self.db.commit()

    # --- Newsletter Subscribers ---
    def list_subscribers(self, *, status: str | None = None) -> list[NewsletterSubscriber]:
        stmt = select(NewsletterSubscriber)
        if status and status in VALID_SUBSCRIBER_STATUSES:
            stmt = stmt.where(NewsletterSubscriber.status == status)
        stmt = stmt.order_by(
            NewsletterSubscriber.subscribed_at.desc(), NewsletterSubscriber.id.desc()
        )
        return list(self.db.scalars(stmt).all())

    def set_subscriber_status(
        self, actor: User, subscriber_id: int, status: str
    ) -> NewsletterSubscriber:
        if status not in VALID_SUBSCRIBER_STATUSES:
            raise BadRequestError("Invalid subscriber status.")
        row = self.db.scalar(
            select(NewsletterSubscriber).where(NewsletterSubscriber.id == subscriber_id)
        )
        if row is None:
            raise NotFoundError("Subscriber not found.")
        row.status = status
        if status == "unsubscribed":
            row.unsubscribed_at = utcnow()
        else:
            row.subscribed_at = utcnow()
            row.unsubscribed_at = None
        self._log(
            actor,
            "cms.newsletter.status",
            "newsletter_subscriber",
            row.id,
            metadata={"status": status},
        )
        self.db.commit()
        return row

    def export_subscribers_csv(self, *, status: str | None = None) -> str:
        rows = self.list_subscribers(status=status)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["email", "status", "subscribed_at", "unsubscribed_at"])
        for r in rows:
            writer.writerow(
                [
                    _csv_safe(r.email),
                    _csv_safe(r.status),
                    _csv_safe(r.subscribed_at.isoformat() if r.subscribed_at else ""),
                    _csv_safe(r.unsubscribed_at.isoformat() if r.unsubscribed_at else ""),
                ]
            )
        return buf.getvalue()

    # --- External Journal Reference Links (ADM11) ---
    def list_journals(self) -> list[JournalReference]:
        stmt = select(JournalReference).order_by(JournalReference.sort_order, JournalReference.code)
        return list(self.db.scalars(stmt).all())

    def get_journal(self, journal_id: int) -> JournalReference:
        row = self.db.scalar(select(JournalReference).where(JournalReference.id == journal_id))
        if row is None:
            raise NotFoundError("Journal reference not found.")
        return row

    def update_journal(
        self,
        actor: User,
        journal_id: int,
        *,
        name: str,
        description: str,
        home_url: str,
        about_url: str = "",
        submission_url: str = "",
        author_guidelines_url: str = "",
        peer_review_url: str = "",
        current_issue_url: str = "",
        archive_url: str = "",
        editorial_board_url: str = "",
        is_featured: bool = False,
        is_active: bool = True,
    ) -> JournalReference:
        row = self.get_journal(journal_id)

        def _https(val: str, *, required: bool = False) -> str:
            cleaned = (val or "").strip()
            if not cleaned:
                if required:
                    raise BadRequestError("Home URL is required and must start with https://.")
                return ""
            if not cleaned.startswith("https://"):
                raise BadRequestError("All journal reference URLs must start with https://.")
            return cleaned[:500]

        row.name = name.strip()[:255] or row.name
        row.description = description.strip()
        row.home_url = _https(home_url, required=True)
        row.about_url = _https(about_url)
        row.submission_url = _https(submission_url)
        row.author_guidelines_url = _https(author_guidelines_url)
        row.peer_review_url = _https(peer_review_url)
        row.current_issue_url = _https(current_issue_url)
        row.archive_url = _https(archive_url)
        row.editorial_board_url = _https(editorial_board_url)
        row.is_featured = is_featured
        row.is_active = is_active
        row.last_verified_at = utcnow()
        self._log(
            actor,
            "journal_reference.update",
            "journal_reference",
            row.id,
            metadata={"code": row.code, "home_url": row.home_url},
        )
        self.db.commit()
        self.db.refresh(row)
        return row
