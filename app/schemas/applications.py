"""Pydantic v2 schemas for Application Framework and manual PaymentRecord APIs."""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

APPLICATION_STATUS = Literal[
    "draft",
    "submitted",
    "under_review",
    "approved",
    "rejected",
    "needs_changes",
    "completed",
    "withdrawn",
]
PAYMENT_STATUS = Literal["pending", "paid", "waived"]
PAYABLE_TYPE = Literal[
    "application",
    "event_registration",
    "nomination",
    "enrollment",
    "book_registration",
    "membership",
]


class ApplicationSubmitRequest(BaseModel):
    form_key: str = Field(..., min_length=2, max_length=80)
    answers: dict[str, Any] = Field(default_factory=dict)
    referral_code: str = Field(default="", max_length=60)
    entity_type: str = Field(default="", max_length=60)
    entity_id: int | None = None


class ApplicationStatusUpdateRequest(BaseModel):
    status: APPLICATION_STATUS
    note: str = Field(default="", max_length=2000)


class PaymentRecordCreate(BaseModel):
    user_id: int | None = None
    payable_type: PAYABLE_TYPE
    payable_id: int = Field(..., ge=1)
    amount: Decimal = Field(..., gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="INR", min_length=3, max_length=10)
    payment_method_note: str = Field(default="", max_length=120)
    reference_note: str = Field(default="", max_length=2000)
    referral_code: str = Field(default="", max_length=60)


class PaymentStatusUpdateRequest(BaseModel):
    status: PAYMENT_STATUS
    payment_method_note: str = Field(default="", max_length=120)
    reference_note: str = Field(default="", max_length=2000)
