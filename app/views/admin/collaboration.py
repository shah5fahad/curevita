"""Admin HTML views for ADM16 Collaboration & MoU Enquiries (collaboration.manage)."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError, NotFoundError
from app.core.templates import render_template
from app.models.collaboration import CollaborationEnquiry
from app.models.identity import User
from app.services.admin_crud import (
    apply_search,
    build_csv_response,
    change_status_with_audit,
    flash_redirect,
    paginate_query,
)

router = APIRouter(prefix="/admin/collaboration", tags=["admin-collaboration"])

VALID_COLLAB_TYPES: tuple[str, ...] = (
    "academic",
    "hospital",
    "laboratory",
    "industry",
    "diagnostic_center",
    "mou",
)
VALID_COLLAB_STATUSES: tuple[str, ...] = ("new", "in_progress", "approved", "resolved", "closed")


def _check_access(request: Request, user: User | None) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or "collaboration.manage" in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to manage collaboration enquiries.")


def _query(db: Session, *, q: str = "", status: str = "", collab_type: str = "", page: int = 1):
    stmt = select(CollaborationEnquiry).where(CollaborationEnquiry.deleted_at.is_(None))
    if status in VALID_COLLAB_STATUSES:
        stmt = stmt.where(CollaborationEnquiry.status == status)
    if collab_type in VALID_COLLAB_TYPES:
        stmt = stmt.where(CollaborationEnquiry.collaboration_type == collab_type)
    stmt = apply_search(
        stmt,
        q,
        (
            CollaborationEnquiry.reference_no,
            CollaborationEnquiry.institution_name,
            CollaborationEnquiry.contact_name,
            CollaborationEnquiry.email,
        ),
    )
    stmt = stmt.order_by(CollaborationEnquiry.created_at.desc(), CollaborationEnquiry.id.desc())
    return paginate_query(db, stmt, page=page, per_page=50)


@router.get("", response_model=None)
@router.get("/", response_model=None)
def admin_collaboration_index(
    request: Request,
    q: str = "",
    status: str = "",
    collaboration_type: str = "",
    view: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    enquiries = _query(db, q=q, status=status, collab_type=collaboration_type).items
    selected = None
    if view:
        selected = db.scalar(
            select(CollaborationEnquiry).where(
                CollaborationEnquiry.id == view, CollaborationEnquiry.deleted_at.is_(None)
            )
        )
        if selected is None:
            raise NotFoundError("Collaboration enquiry not found.")
    return render_template(
        request,
        "admin/collaboration.html",
        {
            "enquiries": enquiries,
            "selected": selected,
            "types": VALID_COLLAB_TYPES,
            "statuses": VALID_COLLAB_STATUSES,
            "filter_q": q.strip(),
            "selected_status": status,
            "selected_type": collaboration_type,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/{enquiry_id}/status", response_model=None)
def admin_collaboration_status(
    enquiry_id: int,
    request: Request,
    status: str = Form(default="in_progress"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    assert user is not None
    row = db.scalar(
        select(CollaborationEnquiry).where(
            CollaborationEnquiry.id == enquiry_id, CollaborationEnquiry.deleted_at.is_(None)
        )
    )
    if row is None:
        raise NotFoundError("Collaboration enquiry not found.")
    try:
        change_status_with_audit(
            db,
            actor=user,
            entity=row,
            new_status=status,
            allowed_statuses=VALID_COLLAB_STATUSES,
            entity_type="collaboration_enquiry",
            action="admin.collaboration.status",
            extra_summary={"reference_no": row.reference_no},
        )
    except AppError as exc:
        return flash_redirect(f"/admin/collaboration?view={enquiry_id}", err=exc.message)
    return flash_redirect(
        f"/admin/collaboration?view={enquiry_id}",
        msg=f"Enquiry {row.reference_no} marked {row.status}.",
    )


@router.get("/export", response_model=None)
def admin_collaboration_export(
    request: Request,
    q: str = "",
    status: str = "",
    collaboration_type: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_access(request, user)
    if guard is not None:
        return guard
    items = _query(db, q=q, status=status, collab_type=collaboration_type).items
    rows = [
        [
            e.reference_no,
            e.collaboration_type,
            e.institution_name,
            e.contact_name,
            e.email,
            e.city_state,
            e.tier,
            e.status,
        ]
        for e in items
    ]
    return build_csv_response(
        ["ref_no", "type", "institution", "contact", "email", "location", "tier", "status"],
        rows,
        filename="collaboration-enquiries.csv",
    )
