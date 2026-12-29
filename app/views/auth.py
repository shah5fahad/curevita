"""HTML routes for authentication pages (A01–A05, logout, and ADM01 admin login)."""

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from app.core.config import Settings
from app.core.dependencies import get_app_settings, get_auth_service, get_optional_user
from app.core.exceptions import AppError
from app.core.security import clear_session_cookie, safe_next_url, set_session_cookie
from app.core.templates import render_template
from app.models.identity import User
from app.schemas.auth import RegisterRequest
from app.services.auth_service import STAFF_ROLES, AuthService

router = APIRouter(tags=["auth-pages"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _is_staff(user: User) -> bool:
    return bool(STAFF_ROLES & set(user.role_names))


@router.get("/auth/login", response_model=None)
def login_page(
    request: Request,
    next: str = "/dashboard",
    current_user: User | None = Depends(get_optional_user),
) -> Response:
    target = safe_next_url(next, "/dashboard")
    if current_user is not None:
        return RedirectResponse(url=target, status_code=303)
    return render_template(
        request,
        "auth/login.html",
        {"next_url": target, "error": None, "message": None},
    )


@router.post("/auth/login", response_model=None)
def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    next: str = Form(default="/dashboard"),
    current_user: User | None = Depends(get_optional_user),
    auth_service: AuthService = Depends(get_auth_service),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    target = safe_next_url(next, "/dashboard")
    if current_user is not None:
        return RedirectResponse(url=target, status_code=303)
    try:
        _, raw_token = auth_service.authenticate(
            email,
            password,
            ip_address=_client_ip(request),
            user_agent=request.headers.get("user-agent", ""),
            existing_session_token=request.cookies.get(cfg.session_cookie_name),
        )
    except AppError as exc:
        return render_template(
            request,
            "auth/login.html",
            {"next_url": target, "error": exc.message, "email": email, "message": None},
            status_code=exc.status_code,
        )
    redirect = RedirectResponse(url=target, status_code=303)
    set_session_cookie(redirect, raw_token, cfg)
    return redirect


@router.get("/auth/register", response_model=None)
def register_page(
    request: Request,
    current_user: User | None = Depends(get_optional_user),
) -> Response:
    if current_user is not None:
        return RedirectResponse(url="/dashboard", status_code=303)
    return render_template(request, "auth/register.html", {"error": None})


@router.post("/auth/register", response_model=None)
def register_submit(
    request: Request,
    background_tasks: BackgroundTasks,
    full_name: str = Form(...),
    email: str = Form(...),
    mobile: str = Form(default=""),
    organization: str = Form(default=""),
    country: str = Form(default=""),
    password: str = Form(...),
    accepted_terms: str = Form(default=""),
    current_user: User | None = Depends(get_optional_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> Response:
    if current_user is not None:
        return RedirectResponse(url="/dashboard", status_code=303)
    try:
        payload = RegisterRequest(
            full_name=full_name,
            email=email,
            mobile=mobile,
            organization=organization,
            country=country,
            password=password,
            accepted_terms=accepted_terms.lower() in ("true", "1", "on", "yes"),
        )
        user, otp_code = auth_service.register(payload)
        background_tasks.add_task(auth_service.send_otp_email, user.email, otp_code)
    except ValidationError as exc:
        msg = exc.errors()[0].get("msg", "Invalid registration details.")
        return render_template(request, "auth/register.html", {"error": msg}, status_code=422)
    except AppError as exc:
        return render_template(
            request, "auth/register.html", {"error": exc.message}, status_code=exc.status_code
        )
    return RedirectResponse(url=f"/auth/verify-email?email={user.email}", status_code=303)


@router.get("/auth/verify-email", response_model=None)
def verify_email_page(
    request: Request,
    email: str = "",
    current_user: User | None = Depends(get_optional_user),
) -> Response:
    if current_user is not None:
        return RedirectResponse(url="/dashboard", status_code=303)
    return render_template(
        request,
        "auth/verify_email.html",
        {"email": email, "error": None, "message": None},
    )


@router.post("/auth/verify-email", response_model=None)
def verify_email_submit(
    request: Request,
    email: str = Form(...),
    otp: str = Form(...),
    auth_service: AuthService = Depends(get_auth_service),
) -> Response:
    try:
        auth_service.verify_email_otp(email, otp.strip())
    except AppError as exc:
        return render_template(
            request,
            "auth/verify_email.html",
            {"email": email, "error": exc.message, "message": None},
            status_code=exc.status_code,
        )
    return render_template(
        request,
        "auth/login.html",
        {
            "next_url": "/dashboard",
            "error": None,
            "message": "Email verified successfully. You can now sign in.",
        },
    )


@router.get("/auth/forgot-password", response_model=None)
def forgot_password_page(
    request: Request,
    current_user: User | None = Depends(get_optional_user),
) -> Response:
    if current_user is not None:
        return RedirectResponse(url="/dashboard", status_code=303)
    return render_template(
        request,
        "auth/forgot_password.html",
        {"error": None, "message": None},
    )


@router.post("/auth/forgot-password", response_class=HTMLResponse)
def forgot_password_submit(
    request: Request,
    background_tasks: BackgroundTasks,
    email: str = Form(...),
    auth_service: AuthService = Depends(get_auth_service),
) -> HTMLResponse:
    issued = auth_service.request_password_reset(email)
    if issued is not None:
        recipient, raw_token = issued
        background_tasks.add_task(auth_service.send_reset_email, recipient, raw_token)
    return render_template(
        request,
        "auth/forgot_password.html",
        {
            "error": None,
            "message": "If an account exists for this email, a password reset link has been sent.",
        },
    )


@router.get("/auth/reset-password", response_class=HTMLResponse)
def reset_password_page(request: Request, token: str = "") -> HTMLResponse:
    return render_template(
        request,
        "auth/reset_password.html",
        {"token": token, "error": None},
    )


@router.post("/auth/reset-password", response_model=None)
def reset_password_submit(
    request: Request,
    token: str = Form(...),
    new_password: str = Form(...),
    auth_service: AuthService = Depends(get_auth_service),
) -> Response:
    try:
        auth_service.reset_password(token, new_password)
    except AppError as exc:
        return render_template(
            request,
            "auth/reset_password.html",
            {"token": token, "error": exc.message},
            status_code=exc.status_code,
        )
    return render_template(
        request,
        "auth/login.html",
        {
            "next_url": "/dashboard",
            "error": None,
            "message": "Password updated successfully. Please sign in with your new password.",
        },
    )


@router.post("/auth/logout")
def logout_submit(
    request: Request,
    auth_service: AuthService = Depends(get_auth_service),
    cfg: Settings = Depends(get_app_settings),
) -> RedirectResponse:
    auth_service.logout(request.cookies.get(cfg.session_cookie_name))
    redirect = RedirectResponse(url="/", status_code=303)
    clear_session_cookie(redirect, cfg)
    return redirect


@router.get("/admin/login", response_model=None)
def admin_login_page(
    request: Request,
    next: str = "/admin",
    current_user: User | None = Depends(get_optional_user),
) -> Response:
    target = safe_next_url(next, "/admin")
    if current_user is not None:
        return RedirectResponse(
            url=target if _is_staff(current_user) else "/dashboard",
            status_code=303,
        )
    return render_template(
        request,
        "admin/login.html",
        {"next_url": target, "error": None},
    )


@router.post("/admin/login", response_model=None)
def admin_login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    next: str = Form(default="/admin"),
    auth_service: AuthService = Depends(get_auth_service),
    cfg: Settings = Depends(get_app_settings),
) -> Response:
    target = safe_next_url(next, "/admin")
    try:
        _, raw_token = auth_service.authenticate(
            email,
            password,
            ip_address=_client_ip(request),
            user_agent=request.headers.get("user-agent", ""),
            require_staff=True,
            existing_session_token=request.cookies.get(cfg.session_cookie_name),
        )
    except AppError as exc:
        return render_template(
            request,
            "admin/login.html",
            {"next_url": target, "error": exc.message},
            status_code=exc.status_code,
        )
    redirect = RedirectResponse(url=target, status_code=303)
    set_session_cookie(redirect, raw_token, cfg)
    return redirect
