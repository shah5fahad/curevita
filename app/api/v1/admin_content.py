"""JSON API endpoints for ADM04 Content Management (pages, page-sections, menus)."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.cms import MenuItem, Page, PageSection
from app.models.identity import User
from app.services.admin_cms_service import AdminCMSService

router = APIRouter(prefix="/api/v1/admin", tags=["admin-content-api"])


class PageSaveRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    slug: str = Field(default="", max_length=150)
    summary: str = Field(default="", max_length=1000)
    body_html: str = Field(default="", max_length=100000)
    status: Literal["draft", "published"] = "draft"


class PageStatusRequest(BaseModel):
    status: Literal["draft", "published"]


class PageSectionRequest(BaseModel):
    section_key: str = Field(min_length=1, max_length=100)
    title: str = Field(default="", max_length=200)
    content_json: dict[str, Any] = Field(default_factory=dict)
    sort_order: int = 0
    is_active: bool = True


class MenuItemRequest(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=1, max_length=500)
    sort_order: int = 0
    open_in_new_tab: bool = False
    is_cta: bool = False
    is_active: bool = True


def _serialize_page(p: Page) -> dict[str, Any]:
    return {
        "id": p.id,
        "slug": p.slug,
        "title": p.title,
        "summary": p.summary,
        "body_html": p.body_html,
        "status": p.status,
        "published_at": p.published_at.isoformat() if p.published_at else None,
        "sections_count": len(p.sections) if p.sections is not None else 0,
    }


def _serialize_section(s: PageSection) -> dict[str, Any]:
    return {
        "id": s.id,
        "page_id": s.page_id,
        "section_key": s.section_key,
        "title": s.title,
        "content_json": s.content_json,
        "sort_order": s.sort_order,
        "is_active": s.is_active,
    }


def _serialize_menu_item(i: MenuItem) -> dict[str, Any]:
    return {
        "id": i.id,
        "menu_id": i.menu_id,
        "label": i.label,
        "url": i.url,
        "sort_order": i.sort_order,
        "open_in_new_tab": i.open_in_new_tab,
        "is_cta": i.is_cta,
        "is_active": i.is_active,
    }


# --- Pages ---
@router.get("/pages", summary="List CMS pages with search, filter, pagination (ADM04)")
def list_admin_pages(
    q: str = Query(default="", max_length=120),
    status: str = Query(default="", max_length=20),
    sort: str = Query(default="slug", max_length=20),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    _actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    res = AdminCMSService(db).list_pages_paginated(
        q=q, status=status, sort=sort, page=page, per_page=per_page
    )
    return {
        "data": [_serialize_page(p) for p in res.items],
        "meta": {
            "total": res.total,
            "page": res.page,
            "per_page": res.per_page,
            "total_pages": res.total_pages,
        },
    }


@router.post("/pages", summary="Create a CMS page (ADM04)")
def create_admin_page(
    payload: PageSaveRequest,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    row = AdminCMSService(db).save_page(
        actor,
        title=payload.title,
        slug=payload.slug,
        summary=payload.summary,
        body_html=payload.body_html,
        status=payload.status,
    )
    return {"data": _serialize_page(row)}


@router.get("/pages/{page_id}", summary="Get CMS page with sections (ADM04)")
def get_admin_page(
    page_id: int,
    _actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = AdminCMSService(db)
    row = svc.get_page(page_id)
    data = _serialize_page(row)
    data["sections"] = [_serialize_section(s) for s in svc.list_page_sections(page_id)]
    return {"data": data}


@router.patch("/pages/{page_id}", summary="Update a CMS page (ADM04)")
def update_admin_page(
    page_id: int,
    payload: PageSaveRequest,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    row = AdminCMSService(db).save_page(
        actor,
        page_id=page_id,
        title=payload.title,
        slug=payload.slug,
        summary=payload.summary,
        body_html=payload.body_html,
        status=payload.status,
    )
    return {"data": _serialize_page(row)}


@router.patch("/pages/{page_id}/status", summary="Change CMS page status (ADM04)")
def update_admin_page_status(
    page_id: int,
    payload: PageStatusRequest,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    row = AdminCMSService(db).set_page_status(actor, page_id, payload.status)
    return {"data": _serialize_page(row)}


@router.delete("/pages/{page_id}", summary="Soft-delete a CMS page (ADM04)")
def delete_admin_page(
    page_id: int,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    AdminCMSService(db).delete_page(actor, page_id)
    return {"data": {"deleted": True, "id": page_id}}


# --- Page Sections ---
@router.get("/pages/{page_id}/sections", summary="List sections of a CMS page (ADM04)")
def list_admin_page_sections(
    page_id: int,
    _actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    sections = AdminCMSService(db).list_page_sections(page_id)
    return {"data": [_serialize_section(s) for s in sections]}


@router.post("/pages/{page_id}/sections", summary="Create a section on a CMS page (ADM04)")
def create_admin_page_section(
    page_id: int,
    payload: PageSectionRequest,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    row = AdminCMSService(db).save_page_section(
        actor,
        page_id=page_id,
        section_key=payload.section_key,
        title=payload.title,
        content_json=payload.content_json,
        sort_order=payload.sort_order,
        is_active=payload.is_active,
    )
    return {"data": _serialize_section(row)}


@router.patch("/page-sections/{section_id}", summary="Update a CMS page section (ADM04)")
def update_admin_page_section(
    section_id: int,
    payload: PageSectionRequest,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = AdminCMSService(db)
    existing = svc.get_page_section(section_id)
    row = svc.save_page_section(
        actor,
        page_id=existing.page_id,
        section_id=section_id,
        section_key=payload.section_key,
        title=payload.title,
        content_json=payload.content_json,
        sort_order=payload.sort_order,
        is_active=payload.is_active,
    )
    return {"data": _serialize_section(row)}


@router.delete("/page-sections/{section_id}", summary="Delete a CMS page section (ADM04)")
def delete_admin_page_section(
    section_id: int,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    AdminCMSService(db).delete_page_section(actor, section_id)
    return {"data": {"deleted": True, "id": section_id}}


# --- Navigation Menus ---
@router.get("/menus", summary="List navigation menus and items (ADM04)")
def list_admin_menus(
    _actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    menus = AdminCMSService(db).list_menus()
    return {
        "data": [
            {
                "id": m.id,
                "code": m.code,
                "name": m.name,
                "items": [_serialize_menu_item(i) for i in m.items],
            }
            for m in menus
        ]
    }


@router.post("/menus/{menu_id}/items", summary="Add a menu item (ADM04)")
def create_admin_menu_item(
    menu_id: int,
    payload: MenuItemRequest,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    item = AdminCMSService(db).add_menu_item(
        actor,
        menu_id=menu_id,
        label=payload.label,
        url=payload.url,
        sort_order=payload.sort_order,
        open_in_new_tab=payload.open_in_new_tab,
        is_cta=payload.is_cta,
    )
    return {"data": _serialize_menu_item(item)}


@router.patch("/menu-items/{item_id}", summary="Update a menu item (ADM04)")
def update_admin_menu_item(
    item_id: int,
    payload: MenuItemRequest,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    item = AdminCMSService(db).update_menu_item(
        actor,
        item_id,
        label=payload.label,
        url=payload.url,
        sort_order=payload.sort_order,
        open_in_new_tab=payload.open_in_new_tab,
        is_cta=payload.is_cta,
        is_active=payload.is_active,
    )
    return {"data": _serialize_menu_item(item)}


@router.delete("/menu-items/{item_id}", summary="Delete a menu item (ADM04)")
def delete_admin_menu_item(
    item_id: int,
    actor: User = Depends(require_permission("cms.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    AdminCMSService(db).delete_menu_item(actor, item_id)
    return {"data": {"deleted": True, "id": item_id}}
