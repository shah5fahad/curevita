"""JSON API endpoints for Application Framework and manual PaymentRecord management (ADM22)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import (
    get_current_user,
    get_optional_user,
    require_permission,
)
from app.core.exceptions import NotFoundError, UnauthorizedError
from app.models.identity import User
from app.schemas.applications import (
    ApplicationStatusUpdateRequest,
    ApplicationSubmitRequest,
    PaymentRecordCreate,
    PaymentStatusUpdateRequest,
)
from app.services.application_service import ApplicationService
from app.services.payment_service import PaymentService

router = APIRouter(prefix="/api/v1", tags=["applications-payments"])


@router.get("/forms", summary="List active configurable Application Framework forms")
def list_application_forms(
    module: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = ApplicationService(db)
    return {"data": [svc.serialize_form(f) for f in svc.list_forms(module=module)]}


@router.get("/forms/{form_key}", summary="Fetch configurable form schema and fields")
def get_application_form(
    form_key: str,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = ApplicationService(db)
    form = svc.get_form_by_key(form_key)
    if form is None:
        raise NotFoundError("Application form not found.")
    return {"data": svc.serialize_form(form)}


@router.post(
    "/applications",
    status_code=status.HTTP_201_CREATED,
    summary="Submit an application using the Application Framework",
)
def submit_application(
    payload: ApplicationSubmitRequest,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = ApplicationService(db)
    form = svc.get_form_by_key(payload.form_key)
    if form is None:
        raise NotFoundError("Application form not found.")
    if form.requires_login and user is None:
        raise UnauthorizedError("Authentication is required to submit this form.")
    row = svc.create_application(
        form_key=payload.form_key,
        user_id=user.id if user is not None else None,
        answers=payload.answers,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        referral_code=payload.referral_code,
        validate_fields=True,
    )
    assert row is not None
    return {"data": {"id": row.id, "reference_no": row.reference_no, "status": row.status}}


@router.get("/me/applications", summary="List current user's applications")
def list_my_applications(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return {"data": ApplicationService(db).list_user_applications(user.id)}


@router.get("/me/applications/{application_id}", summary="Current user's application detail")
def get_my_application(
    application_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return {"data": ApplicationService(db).get_user_application(application_id, user.id)}


@router.patch(
    "/admin/applications/{application_id}/status",
    summary="Transition application status with append-only history",
)
def admin_update_application_status(
    application_id: int,
    payload: ApplicationStatusUpdateRequest,
    actor: User = Depends(require_permission("nominations.review")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    row = ApplicationService(db).transition_status(
        application_id,
        payload.status,
        actor=actor,
        note=payload.note,
    )
    return {"data": {"id": row.id, "reference_no": row.reference_no, "status": row.status}}


@router.get("/me/payments", summary="List current user's offline payment records")
def list_my_payments(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return {"data": PaymentService(db).list_user_payments(user.id)}


@router.get("/admin/payments", summary="List manual payment records (ADM22)")
def admin_list_payments(
    status: str | None = None,
    _actor: User = Depends(require_permission("payments.verify")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = PaymentService(db)
    return {"data": [svc.serialize(r) for r in svc.list_records(status=status)]}


@router.post(
    "/admin/payments",
    status_code=status.HTTP_201_CREATED,
    summary="Create a manual payment record (ADM22)",
)
def admin_create_payment(
    payload: PaymentRecordCreate,
    actor: User = Depends(require_permission("payments.verify")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = PaymentService(db)
    rec = svc.create_record(
        user_id=payload.user_id,
        payable_type=payload.payable_type,
        payable_id=payload.payable_id,
        amount=payload.amount,
        currency=payload.currency,
        payment_method_note=payload.payment_method_note,
        reference_note=payload.reference_note,
        referral_code=payload.referral_code,
        actor=actor,
    )
    return {"data": svc.serialize(rec)}


@router.patch(
    "/admin/payments/{payment_id}",
    summary="Mark a manual payment record pending/paid/waived with reference note (ADM22)",
)
def admin_update_payment(
    payment_id: int,
    payload: PaymentStatusUpdateRequest,
    actor: User = Depends(require_permission("payments.verify")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    svc = PaymentService(db)
    rec = svc.update_status(
        payment_id,
        status=payload.status,
        actor=actor,
        payment_method_note=payload.payment_method_note,
        reference_note=payload.reference_note,
    )
    return {"data": svc.serialize(rec)}
