"""JSON API endpoints for Earn with Curevita (P13, P91–P97)."""

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.identity import User
from app.services.earn_service import EARN_PROGRAMS, PROGRAM_BY_SLUG, EarnService

router = APIRouter(prefix="/api/v1", tags=["earn-api"])


class AffiliateApplyPayload(BaseModel):
    notes: str = ""


class PayoutRequestPayload(BaseModel):
    affiliate_id: int
    amount: float = Field(gt=0)


@router.get("/earn/programs", summary="List Earn with Curevita program tracks (P91–P96)")
def list_earn_programs() -> dict[str, Any]:
    return {"data": [EarnService.serialize_program(p) for p in EARN_PROGRAMS]}


@router.post("/earn/programs/{program}/apply", summary="Apply as an affiliate candidate (P97)")
def apply_earn_program(
    program: str,
    payload: AffiliateApplyPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    spec = PROGRAM_BY_SLUG.get(program.strip().lower())
    prog_key = spec["key"] if spec else program.strip().lower()
    svc = EarnService(db)
    row = svc.apply_affiliate(user, program_type=prog_key, notes=payload.notes)
    return {"data": svc.serialize_affiliate(row)}


@router.get("/me/affiliate", summary="Get authenticated user's affiliate profiles & totals")
def my_affiliate(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = EarnService(db)
    dash = svc.get_user_dashboard(user)
    return {
        "data": {
            "affiliates": [svc.serialize_affiliate(a) for a in dash["affiliates"]],
            "totals": {k: float(v) for k, v in dash["totals"].items()},
        }
    }


@router.get("/me/affiliate/referral-code", summary="Get referral codes for approved profiles")
def my_referral_codes(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dash = EarnService(db).get_user_dashboard(user)
    return {
        "data": [
            {
                "id": c.id,
                "affiliate_id": c.affiliate_id,
                "code": c.code,
                "commission_pct": float(c.commission_pct),
                "is_active": c.is_active,
            }
            for c in dash["codes"]
        ]
    }


@router.get("/me/affiliate/referrals", summary="List attributed referrals for current user")
def my_referrals(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dash = EarnService(db).get_user_dashboard(user)
    return {
        "data": [
            {
                "id": r.id,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "payment_record_id": r.payment_record_id,
                "attributed_at": r.attributed_at.isoformat(),
                "commission_amount": float(r.commission.amount) if r.commission else None,
                "commission_status": r.commission.status if r.commission else None,
            }
            for r in dash["referrals"]
        ]
    }


@router.get("/me/affiliate/earnings", summary="List commissions and earnings totals")
def my_earnings(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dash = EarnService(db).get_user_dashboard(user)
    return {
        "data": {
            "totals": {k: float(v) for k, v in dash["totals"].items()},
            "commissions": [
                {
                    "id": c.id,
                    "referral_id": c.referral_id,
                    "amount": float(c.amount),
                    "currency": c.currency,
                    "status": c.status,
                    "payout_request_id": c.payout_request_id,
                }
                for c in dash["commissions"]
            ],
        }
    }


@router.post("/me/affiliate/payout-requests", summary="Submit a manual payout request")
def create_payout_request(
    payload: PayoutRequestPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = EarnService(db)
    pr = svc.request_payout(user, affiliate_id=payload.affiliate_id, amount=payload.amount)
    return {"data": svc.serialize_payout(pr)}


@router.get("/me/affiliate/payout-requests", summary="List affiliate payout request history")
def list_payout_requests(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = EarnService(db)
    dash = svc.get_user_dashboard(user)
    return {"data": [svc.serialize_payout(pr) for pr in dash["payouts"]]}
