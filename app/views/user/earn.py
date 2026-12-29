"""User dashboard HTML views for Earn with Curevita Affiliate Portal."""

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_optional_user, require_login_redirect
from app.core.exceptions import AppError
from app.core.templates import render_template
from app.models.identity import User
from app.services.admin_crud import flash_redirect
from app.services.earn_service import PROGRAM_MAP, EarnService

router = APIRouter(prefix="/dashboard/affiliate", tags=["user-affiliate"])


@router.get("", response_model=None)
@router.get("/", response_model=None)
def user_affiliate_dashboard(
    request: Request,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    dash = EarnService(db).get_user_dashboard(user)
    return render_template(
        request,
        "user/affiliate.html",
        {
            **dash,
            "program_map": PROGRAM_MAP,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/payout-requests", response_model=None)
def user_affiliate_payout_request(
    request: Request,
    affiliate_id: str = Form(default=""),
    amount: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    try:
        aid = int(affiliate_id) if affiliate_id.strip().isdigit() else 0
        if aid <= 0:
            raise AppError("Please select an approved affiliate profile.")
        EarnService(db).request_payout(user, affiliate_id=aid, amount=amount)
    except AppError as exc:
        return flash_redirect("/dashboard/affiliate", err=exc.message)
    return flash_redirect("/dashboard/affiliate", msg="Payout request submitted for manual review.")
