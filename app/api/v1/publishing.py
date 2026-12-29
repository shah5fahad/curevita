"""JSON API endpoints for Writing & Publishing (/api/v1/publishing/*)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.dependencies import get_app_settings, get_current_user, get_optional_user
from app.core.exceptions import NotFoundError
from app.models.identity import User
from app.schemas.publishing import BookRegistrationCreate, PublishingEnquiryCreate
from app.services.publishing_service import PublishingService

router = APIRouter(prefix="/api/v1", tags=["publishing"])


@router.get("/publishing/services", summary="Publishing service catalog (P05)")
def list_publishing_services(
    category: str | None = None,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": PublishingService(db, app_settings=cfg).list_services(category=category)}


@router.get("/publishing/services/{slug}", summary="Publishing service detail (P32–P39)")
def get_publishing_service(
    slug: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    item = PublishingService(db, app_settings=cfg).get_service_detail(slug)
    if item is None:
        raise NotFoundError("Publishing service not found.")
    return {"data": item}


@router.get("/publishing/packages", summary="Informational publishing packages (P40)")
def list_publishing_packages(
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": PublishingService(db, app_settings=cfg).list_packages()}


@router.get("/publishing/authors", summary="Author spotlight profiles (P41)")
def list_publishing_authors(
    spotlight: bool = False,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": PublishingService(db, app_settings=cfg).list_authors(spotlight_only=spotlight)}


@router.post(
    "/publishing/enquiries",
    status_code=status.HTTP_201_CREATED,
    summary="Submit a 6-section writing & publishing enquiry (P42)",
)
async def create_publishing_enquiry(
    payload: PublishingEnquiryCreate,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    enquiry = await PublishingService(db, app_settings=cfg).create_enquiry(
        payload,
        user_id=user.id if user is not None else None,
    )
    if enquiry is None:
        return {"data": {"status": "new"}}
    return {"data": {"reference_no": enquiry.reference_no, "status": enquiry.status}}


@router.get(
    "/publishing/enquiries/track",
    summary="Track publishing enquiry or book registration by ref and email",
)
def track_publishing_reference(
    ref: str,
    email: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    result = PublishingService(db, app_settings=cfg).track_reference(ref, email)
    if result is None:
        raise NotFoundError("Publishing enquiry or registration not found.")
    return {"data": result}


@router.post(
    "/publishing/book-registrations",
    status_code=status.HTTP_201_CREATED,
    summary="Register a book for publication (P43, auth required)",
)
async def create_book_registration(
    payload: BookRegistrationCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    reg = await PublishingService(db, app_settings=cfg).create_book_registration(payload, user=user)
    if reg is None:
        return {"data": {"status": "submitted"}}
    return {"data": {"reference_no": reg.reference_no, "status": reg.status}}


@router.get("/me/publishing-enquiries", summary="List current user's publishing enquiries")
def list_my_publishing_enquiries(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": PublishingService(db, app_settings=cfg).list_user_enquiries(user.id)}


@router.get("/me/book-registrations", summary="List current user's book registrations")
def list_my_book_registrations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {"data": PublishingService(db, app_settings=cfg).list_user_book_registrations(user.id)}


@router.get("/books", summary="Published books catalog (P53)")
def list_books(
    category: str | None = None,
    year: int | None = None,
    q: str | None = None,
    featured: bool | None = None,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    return {
        "data": PublishingService(db, app_settings=cfg).list_books(
            category=category, year=year, q=q, featured=featured
        )
    }


@router.get("/books/{slug}", summary="Published book detail with manual ISBN/DOI (P53)")
def get_book_detail(
    slug: str,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    book = PublishingService(db, app_settings=cfg).get_book_detail(slug)
    if book is None:
        raise NotFoundError("Book not found.")
    return {"data": book}
