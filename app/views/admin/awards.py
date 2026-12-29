"""Admin HTML views for ADM14 Awards & Categories and ADM15 Nomination Review."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError, ForbiddenError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_awards_service import (
    VALID_AWARD_STATUSES,
    VALID_AWARD_TYPES,
    VALID_NOMINATION_STATUSES,
    AdminAwardsService,
)
from app.services.admin_crud import build_csv_response, flash_redirect

router = APIRouter(prefix="/admin", tags=["admin-awards"])


def _check_perm(request: Request, user: User | None, permission: str) -> Response | None:
    if user is None:
        return require_login_redirect(request, login_path="/admin/login")
    if user.has_role("super_admin") or permission in user.permission_codes:
        return None
    raise ForbiddenError("You do not have permission to access this module.")


def _to_int(raw: str, default: int = 2026) -> int:
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return default


# --- ADM14 Awards & Categories ---
@router.get("/awards", response_model=None)
def admin_awards_index(
    request: Request,
    q: str = "",
    award_type: str = "",
    status: str = "",
    award_id: int | None = None,
    edit: int | None = None,
    new: int = 0,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "awards.manage")
    if guard is not None:
        return guard
    svc = AdminAwardsService(db)
    awards = svc.list_awards(q=q, award_type=award_type, status=status)
    editing = svc.get_award(edit) if edit else None
    selected = (
        editing
        if editing is not None
        else (svc.get_award(award_id) if award_id else (awards[0] if awards and not new else None))
    )
    return render_template(
        request,
        "admin/awards.html",
        {
            "awards": awards,
            "selected_award": selected,
            "editing": editing,
            "show_create_form": bool(new),
            "winners": svc.list_winners(),
            "award_types": VALID_AWARD_TYPES,
            "award_statuses": VALID_AWARD_STATUSES,
            "filter_q": q.strip(),
            "selected_type": award_type,
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/awards", response_model=None)
def admin_award_save(
    request: Request,
    award_id: str = Form(default=""),
    title: str = Form(default=""),
    slug: str = Form(default=""),
    year: str = Form(default="2026"),
    award_type: str = Form(default="research"),
    summary: str = Form(default=""),
    eligibility_html: str = Form(default=""),
    guidelines_html: str = Form(default=""),
    fee_amount: str = Form(default=""),
    fee_currency: str = Form(default="INR"),
    fee_note: str = Form(default=""),
    nomination_deadline: str = Form(default=""),
    status: str = Form(default="open"),
    is_featured: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "awards.manage")
    if guard is not None:
        return guard
    assert user is not None
    try:
        aid = int(award_id) if award_id.strip().isdigit() else None
        row = AdminAwardsService(db).save_award(
            user,
            award_id=aid,
            title=title,
            slug=slug,
            year=_to_int(year, 2026),
            award_type=award_type,
            summary=summary,
            eligibility_html=eligibility_html,
            guidelines_html=guidelines_html,
            fee_amount=fee_amount,
            fee_currency=fee_currency,
            fee_note=fee_note,
            nomination_deadline=nomination_deadline or None,
            status=status,
            is_featured=is_featured.lower() in ("1", "true", "on", "yes"),
        )
    except AppError as exc:
        return flash_redirect("/admin/awards", err=exc.message)
    return flash_redirect(f"/admin/awards?award_id={row.id}", msg="Award saved.")


@router.post("/awards/{award_id}/delete", response_model=None)
def admin_award_delete(
    award_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "awards.manage")
    if guard is not None:
        return guard
    assert user is not None
    AdminAwardsService(db).delete_award(user, award_id)
    return flash_redirect("/admin/awards", msg="Award deleted.")


@router.post("/awards/{award_id}/categories", response_model=None)
def admin_award_category_add(
    award_id: int,
    request: Request,
    name: str = Form(default=""),
    subject_track: str = Form(default=""),
    description: str = Form(default=""),
    sort_order: str = Form(default="0"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "awards.manage")
    if guard is not None:
        return guard
    assert user is not None
    try:
        AdminAwardsService(db).add_category(
            user,
            award_id=award_id,
            name=name,
            subject_track=subject_track,
            description=description,
            sort_order=_to_int(sort_order, 0),
        )
    except AppError as exc:
        return flash_redirect(f"/admin/awards?award_id={award_id}", err=exc.message)
    return flash_redirect(f"/admin/awards?award_id={award_id}", msg="Category added.")


@router.post("/awards/categories/{category_id}/delete", response_model=None)
def admin_award_category_delete(
    category_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "awards.manage")
    if guard is not None:
        return guard
    assert user is not None
    cat = AdminAwardsService(db).delete_category(user, category_id)
    return flash_redirect(f"/admin/awards?award_id={cat.award_id}", msg="Category deleted.")


# --- ADM15 Nomination Review & Winner Publishing ---
@router.get("/nominations", response_model=None)
def admin_nominations_index(
    request: Request,
    q: str = "",
    status: str = "",
    view: int | None = None,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "nominations.review")
    if guard is not None:
        return guard
    svc = AdminAwardsService(db)
    noms = svc.list_nominations(q=q, status=status, page=1, per_page=50).items
    selected = svc.get_nomination(view) if view else None
    docs = svc.list_nomination_documents(selected) if selected else []
    return render_template(
        request,
        "admin/nominations.html",
        {
            "nominations": noms,
            "selected_nomination": selected,
            "nomination_docs": docs,
            "statuses": VALID_NOMINATION_STATUSES,
            "filter_q": q.strip(),
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/nominations/{nomination_id}/status", response_model=None)
def admin_nomination_status(
    nomination_id: int,
    request: Request,
    status: str = Form(default="under_review"),
    note: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "nominations.review")
    if guard is not None:
        return guard
    assert user is not None
    try:
        row = AdminAwardsService(db).update_nomination_status(
            user, nomination_id, status=status, note=note
        )
    except AppError as exc:
        return flash_redirect(f"/admin/nominations?view={nomination_id}", err=exc.message)
    return flash_redirect(
        f"/admin/nominations?view={nomination_id}",
        msg=f"Nomination {row.reference_no} marked {row.status}.",
    )


@router.post("/nominations/documents/{doc_id}/verify", response_model=None)
def admin_nomination_doc_verify(
    doc_id: int,
    request: Request,
    nomination_id: str = Form(default=""),
    is_verified: str = Form(default=""),
    note: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "nominations.review")
    if guard is not None:
        return guard
    assert user is not None
    AdminAwardsService(db).verify_document(
        user,
        doc_id,
        is_verified=is_verified.lower() in ("1", "true", "on", "yes"),
        note=note,
    )
    dest = (
        f"/admin/nominations?view={nomination_id}"
        if nomination_id.strip().isdigit()
        else "/admin/nominations"
    )
    return flash_redirect(dest, msg="Document verification status updated.")


@router.post("/nominations/{nomination_id}/publish-winner", response_model=None)
def admin_nomination_publish_winner(
    nomination_id: int,
    request: Request,
    citation: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "nominations.review")
    if guard is not None:
        return guard
    assert user is not None
    w = AdminAwardsService(db).publish_winner_from_nomination(
        user, nomination_id, citation=citation
    )
    return flash_redirect(
        f"/admin/nominations?view={nomination_id}",
        msg=f"Published winner: {w.winner_name}.",
    )


@router.get("/nominations/export", response_model=None)
def admin_nominations_export(
    request: Request,
    q: str = "",
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    guard = _check_perm(request, user, "nominations.review")
    if guard is not None:
        return guard
    items = AdminAwardsService(db).list_nominations(q=q, status=status, page=1, per_page=100).items
    rows = [
        [
            n.reference_no,
            n.nominee_name,
            n.nominee_email,
            n.nominee_type,
            n.organization,
            n.award.title if n.award else "",
            n.status,
        ]
        for n in items
    ]
    return build_csv_response(
        ["ref_no", "nominee", "email", "type", "organization", "award", "status"],
        rows,
        filename="nominations.csv",
    )
