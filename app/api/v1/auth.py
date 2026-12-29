"""JSON API endpoints for authentication (/api/v1/auth/* and /api/v1/admin/auth/login)."""

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status

from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    get_auth_service,
    get_current_session,
    get_current_user,
)
from app.core.security import clear_session_cookie, set_session_cookie
from app.models.identity import User, UserSession
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResendOTPRequest,
    ResetPasswordRequest,
    UserPublic,
    VerifyEmailRequest,
)
from app.services.auth_service import AuthService

router = APIRouter(tags=["auth"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _serialize_user(user: User) -> dict[str, object]:
    return UserPublic(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        roles=user.role_names,
        email_verified=user.email_verified,
        is_active=user.is_active,
    ).model_dump()


@router.get("/api/v1/auth/csrf", summary="Get active CSRF token")
def get_csrf_token(request: Request) -> dict[str, object]:
    return {"data": {"csrf_token": getattr(request.state, "csrf_token", "")}}


@router.post(
    "/api/v1/auth/register",
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account and send email OTP (A02)",
)
def register_user(
    payload: RegisterRequest,
    background_tasks: BackgroundTasks,
    auth_service: AuthService = Depends(get_auth_service),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    user, otp_code = auth_service.register(payload)
    background_tasks.add_task(auth_service.send_otp_email, user.email, otp_code)
    return {
        "data": {
            "id": user.id,
            "email": user.email,
            "email_verified": user.email_verified,
            "otp_expires_in": cfg.otp_expire_minutes * 60,
        }
    }


@router.post("/api/v1/auth/verify-email", summary="Verify email address via OTP (A03)")
def verify_email(
    payload: VerifyEmailRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, object]:
    user = auth_service.verify_email_otp(payload.email, payload.otp)
    return {"data": {"email_verified": user.email_verified}}


@router.post("/api/v1/auth/resend-otp", summary="Resend email verification OTP (throttled)")
def resend_otp(
    payload: ResendOTPRequest,
    background_tasks: BackgroundTasks,
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, object]:
    issued = auth_service.resend_otp(payload.email)
    if issued is not None:
        email, code = issued
        background_tasks.add_task(auth_service.send_otp_email, email, code)
    # Generic success message to avoid revealing whether an email is registered.
    return {
        "data": {
            "message": "If an unverified account exists for this email, a new OTP has been sent."
        }
    }


@router.post("/api/v1/auth/login", summary="Authenticate user and start session (A01)")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    existing_token = request.cookies.get(cfg.session_cookie_name)
    user, raw_session_token = auth_service.authenticate(
        payload.email,
        payload.password,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
        require_staff=False,
        existing_session_token=existing_token,
    )
    set_session_cookie(response, raw_session_token, cfg)
    return {"data": {"user": _serialize_user(user)}}


@router.post(
    "/api/v1/admin/auth/login",
    summary="Authenticate staff/admin user for admin portal (ADM01)",
)
def admin_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    existing_token = request.cookies.get(cfg.session_cookie_name)
    user, raw_session_token = auth_service.authenticate(
        payload.email,
        payload.password,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
        require_staff=True,
        existing_session_token=existing_token,
    )
    set_session_cookie(response, raw_session_token, cfg)
    return {"data": {"user": _serialize_user(user)}}


@router.post("/api/v1/auth/logout", summary="Invalidate active session and clear cookie")
def logout(
    request: Request,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    raw_token = request.cookies.get(cfg.session_cookie_name)
    auth_service.logout(raw_token)
    clear_session_cookie(response, cfg)
    return {"data": {"logged_out": True}}


@router.post("/api/v1/auth/forgot-password", summary="Request password reset link (A04)")
def forgot_password(
    payload: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, object]:
    issued = auth_service.request_password_reset(payload.email)
    if issued is not None:
        email, raw_token = issued
        background_tasks.add_task(auth_service.send_reset_email, email, raw_token)
    return {
        "data": {
            "message": "If an account exists for this email, a password reset link has been sent."
        }
    }


@router.post("/api/v1/auth/reset-password", summary="Reset password using single-use token (A05)")
def reset_password(
    payload: ResetPasswordRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, object]:
    auth_service.reset_password(payload.token, payload.new_password)
    return {"data": {"password_reset": True}}


@router.post("/api/v1/auth/change-password", summary="Change password for authenticated user")
def change_password(
    payload: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    session_row: UserSession | None = Depends(get_current_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, object]:
    auth_service.change_password(
        user,
        payload.current_password,
        payload.new_password,
        keep_session_id=session_row.id if session_row is not None else None,
    )
    return {"data": {"password_changed": True}}


@router.get("/api/v1/auth/me", summary="Get currently authenticated user and roles")
def get_me(user: User = Depends(get_current_user)) -> dict[str, object]:
    return {"data": {"user": _serialize_user(user)}}
