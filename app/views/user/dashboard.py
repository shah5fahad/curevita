"""User Dashboard HTML views — A06 Dashboard Overview."""

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_optional_user, require_login_redirect
from app.core.exceptions import AppError
from app.core.templates import render_template
from app.models.identity import User
from app.schemas.dashboard import ProfileUpdateRequest
from app.services.dashboard_service import UserDashboardService
from app.services.file_service import FileService

APPLICATION_STATUS_OPTIONS = (
    "submitted",
    "under_review",
    "needs_changes",
    "approved",
    "rejected",
    "completed",
    "withdrawn",
)

router = APIRouter(prefix="/dashboard", tags=["user-dashboard"])


@router.get("", response_model=None)
@router.get("/", response_model=None)
def dashboard_overview(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    overview = UserDashboardService(db).get_overview(user.id)
    return render_template(
        request,
        "user/dashboard.html",
        {
            "stats": overview["stats"],
            "recent_activity": overview["recent_activity"],
            "notifications": overview["notifications"],
        },
    )


@router.get("/profile", response_model=None)
def profile_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    profile = UserDashboardService(db).serialize_profile(user)
    return render_template(
        request,
        "user/profile.html",
        {"profile": profile, "message": None, "error": None},
    )


@router.post("/profile", response_model=None)
def profile_update_submit(
    request: Request,
    full_name: str = Form(default=""),
    mobile: str = Form(default=""),
    country: str = Form(default=""),
    organization: str = Form(default=""),
    designation: str = Form(default=""),
    department: str = Form(default=""),
    orcid: str = Form(default=""),
    qualification: str = Form(default=""),
    bio: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = UserDashboardService(db)
    form_values = {
        "full_name": full_name,
        "email": user.email,
        "mobile": mobile,
        "country": country,
        "organization": organization,
        "designation": designation,
        "department": department,
        "orcid": orcid,
        "qualification": qualification,
        "bio": bio,
        "email_verified": user.email_verified,
        "orcid_url": "",
    }
    try:
        payload = ProfileUpdateRequest(
            full_name=full_name,
            mobile=mobile,
            country=country,
            organization=organization,
            designation=designation,
            department=department,
            orcid=orcid,
            qualification=qualification,
            bio=bio,
        )
        updated = svc.update_profile(user, payload)
    except ValidationError as exc:
        return render_template(
            request,
            "user/profile.html",
            {
                "profile": form_values,
                "message": None,
                "error": exc.errors()[0].get("msg", "Invalid profile details."),
            },
            status_code=422,
        )
    return render_template(
        request,
        "user/profile.html",
        {
            "profile": svc.serialize_profile(updated),
            "message": "Your profile has been updated.",
            "error": None,
        },
    )


@router.get("/applications", response_model=None)
def my_applications_list(
    request: Request,
    status: str = "",
    form_key: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    data = UserDashboardService(db).list_user_applications(
        user.id,
        status=status or None,
        form_key=form_key or None,
    )
    return render_template(
        request,
        "user/applications/list.html",
        {
            "applications": data["items"],
            "forms": data["forms"],
            "statuses": APPLICATION_STATUS_OPTIONS,
            "selected_status": status,
            "selected_form": form_key,
        },
    )


@router.get("/applications/{application_id}", response_model=None)
def my_application_detail(
    application_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    detail = UserDashboardService(db).get_user_application_detail(application_id, user.id)
    return render_template(
        request,
        "user/applications/detail.html",
        {"application": detail},
    )


@router.get("/documents/{file_id}/download", response_model=None)
def download_my_document(
    file_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    file_rec, disk_path = FileService(db, app_settings=cfg).get_download_target(file_id, user)
    return FileResponse(
        path=disk_path,
        media_type=file_rec.mime_type,
        filename=file_rec.original_name,
        headers={
            "Content-Disposition": f'attachment; filename="{file_rec.original_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/documents", response_model=None)
def my_documents_page(
    request: Request,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    docs = UserDashboardService(db).get_user_documents(user.id)
    return render_template(
        request,
        "user/documents.html",
        {"documents": docs, "message": msg or None, "error": err or None},
    )


@router.post("/documents", response_model=None)
async def upload_my_document(
    request: Request,
    purpose: str = Form(default="other"),
    document: UploadFile | None = File(default=None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = UserDashboardService(db)
    safe_purpose = purpose if purpose in ("application", "enquiry", "other") else "other"
    if document is None or not document.filename:
        return render_template(
            request,
            "user/documents.html",
            {
                "documents": svc.get_user_documents(user.id),
                "message": None,
                "error": "Please select a file to upload.",
            },
            status_code=400,
        )
    try:
        await FileService(db, app_settings=cfg).save_upload(
            document,
            purpose=safe_purpose,
            uploaded_by=user.id,
            is_public=False,
        )
    except AppError as exc:
        return render_template(
            request,
            "user/documents.html",
            {
                "documents": svc.get_user_documents(user.id),
                "message": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )
    return RedirectResponse(url="/dashboard/documents?msg=Document+uploaded.", status_code=303)


@router.post("/documents/{file_id}/delete", response_model=None)
def delete_my_document(
    file_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    FileService(db, app_settings=cfg).soft_delete(file_id, user)
    return RedirectResponse(url="/dashboard/documents?msg=Document+removed.", status_code=303)


@router.get("/notifications", response_model=None)
def my_notifications_page(
    request: Request,
    unread: str = "",
    msg: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    data = UserDashboardService(db).get_user_notifications(user.id, unread_only=unread == "1")
    return render_template(
        request,
        "user/notifications.html",
        {
            "notifications": data["items"],
            "unread_count": data["unread_count"],
            "preferences": data["preferences"],
            "unread_only": unread == "1",
            "message": msg or None,
        },
    )


@router.post("/notifications/read-all", response_model=None)
def mark_all_read(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    UserDashboardService(db).mark_all_notifications_read(user.id)
    return RedirectResponse(
        url="/dashboard/notifications?msg=All+notifications+marked+as+read.", status_code=303
    )


@router.post("/notifications/preferences", response_model=None)
def update_notification_preferences(
    request: Request,
    email_application_alerts: str = Form(default=""),
    email_event_alerts: str = Form(default=""),
    email_newsletter: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    truthy = ("1", "true", "on", "yes")
    UserDashboardService(db).save_notification_preferences(
        user.id,
        email_application_alerts=email_application_alerts.lower() in truthy,
        email_event_alerts=email_event_alerts.lower() in truthy,
        email_newsletter=email_newsletter.lower() in truthy,
    )
    return RedirectResponse(
        url="/dashboard/notifications?msg=Email+preferences+saved.", status_code=303
    )


@router.post("/notifications/{notification_id}/read", response_model=None)
def mark_single_read(
    notification_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    UserDashboardService(db).mark_notification_read(notification_id, user.id)
    return RedirectResponse(url="/dashboard/notifications", status_code=303)


@router.get("/support", response_model=None)
def my_support_list(
    request: Request,
    status: str = "",
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    tickets = UserDashboardService(db).list_user_tickets(user.id, status=status or None)
    return render_template(
        request,
        "user/support/list.html",
        {
            "tickets": tickets,
            "selected_status": status,
            "message": msg or None,
            "error": err or None,
        },
    )


@router.post("/support", response_model=None)
def create_support_ticket(
    request: Request,
    subject: str = Form(default=""),
    category: str = Form(default="general"),
    priority: str = Form(default="normal"),
    body: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = UserDashboardService(db)
    try:
        ticket = svc.create_ticket(
            user, subject=subject, category=category, priority=priority, body=body
        )
    except AppError as exc:
        return render_template(
            request,
            "user/support/list.html",
            {
                "tickets": svc.list_user_tickets(user.id),
                "selected_status": "",
                "message": None,
                "error": exc.message,
            },
            status_code=exc.status_code,
        )
    return RedirectResponse(url=f"/dashboard/support/{ticket.id}", status_code=303)


@router.get("/support/{ticket_id}", response_model=None)
def my_support_detail(
    ticket_id: int,
    request: Request,
    msg: str = "",
    err: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    ticket = UserDashboardService(db).get_user_ticket_detail(ticket_id, user.id)
    return render_template(
        request,
        "user/support/detail.html",
        {"ticket": ticket, "message": msg or None, "error": err or None},
    )


@router.post("/support/{ticket_id}/reply", response_model=None)
def reply_support_ticket(
    ticket_id: int,
    request: Request,
    body: str = Form(default=""),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = UserDashboardService(db)
    try:
        svc.reply_to_ticket(ticket_id, user, body)
    except AppError as exc:
        if exc.status_code == 404:
            raise
        ticket = svc.get_user_ticket_detail(ticket_id, user.id)
        return render_template(
            request,
            "user/support/detail.html",
            {"ticket": ticket, "message": None, "error": exc.message},
            status_code=exc.status_code,
        )
    return RedirectResponse(
        url=f"/dashboard/support/{ticket_id}?msg=Reply+posted.", status_code=303
    )


@router.post("/support/{ticket_id}/close", response_model=None)
def close_support_ticket(
    ticket_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    UserDashboardService(db).close_ticket(ticket_id, user.id)
    return RedirectResponse(
        url=f"/dashboard/support/{ticket_id}?msg=Ticket+closed.", status_code=303
    )


@router.get("/registrations", response_model=None)
def my_registrations_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    data = UserDashboardService(db).get_user_registrations(user.id)
    return render_template(request, "user/registrations.html", data)


@router.get("/nominations", response_model=None)
def my_nominations_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    nominations = UserDashboardService(db).get_user_nominations(user.id)
    return render_template(request, "user/nominations.html", {"nominations": nominations})


@router.get("/submissions", response_model=None)
def my_submissions_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    data = UserDashboardService(db).get_user_submissions(user.id)
    return render_template(request, "user/submissions.html", data)


@router.get("/payments", response_model=None)
def my_payments_page(
    request: Request,
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    data = UserDashboardService(db).get_user_payments(user.id, status=status or None)
    return render_template(
        request,
        "user/payments.html",
        {
            "payments": data["items"],
            "summary": data["summary"],
            "selected_status": status,
        },
    )


@router.get("/certificates", response_model=None)
def my_certificates_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    certs = UserDashboardService(db).get_user_certificates(user.id)
    return render_template(request, "user/certificates.html", {"certificates": certs})


@router.get("/certificates/{certificate_id}/download", response_model=None)
def download_my_certificate(
    certificate_id: int,
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    if user is None:
        return require_login_redirect(request, login_path="/auth/login")
    svc = UserDashboardService(db)
    cert = svc.get_user_certificate_for_download(certificate_id, user)
    if cert.pdf_file_id is not None:
        file_rec, disk_path = FileService(db, app_settings=cfg).get_download_target(
            cert.pdf_file_id, user
        )
        return FileResponse(
            path=disk_path,
            media_type=file_rec.mime_type,
            filename=f"{cert.certificate_no}.pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{cert.certificate_no}.pdf"',
                "X-Content-Type-Options": "nosniff",
            },
        )
    html_doc = svc.render_certificate_html(cert, cfg.site_url)
    return Response(
        content=html_doc,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{cert.certificate_no}.html"',
            "X-Content-Type-Options": "nosniff",
        },
    )
