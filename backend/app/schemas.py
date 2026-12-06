from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional, Literal
from pydantic import BaseModel, Field, field_validator
from app.models import RoleEnum, ClaimStatus

ALLOWED_CATEGORIES = [
    "Meals & Entertainment",
    "Travel & Transit",
    "Lodging",
    "Office Supplies",
    "Software & SaaS",
    "Other",
]

# --- LLM Output Schema ---
class FieldExtraction(BaseModel):
    value: Optional[str] = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

class AmountExtraction(BaseModel):
    value: Optional[float] = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

class ReceiptExtractionSchema(BaseModel):
    amount: AmountExtraction = Field(default_factory=AmountExtraction)
    date: FieldExtraction = Field(default_factory=FieldExtraction)
    vendor: FieldExtraction = Field(default_factory=FieldExtraction)
    category: FieldExtraction = Field(default_factory=FieldExtraction)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: FieldExtraction) -> FieldExtraction:
        if v.value and v.value not in ALLOWED_CATEGORIES:
            # Map unknown category to Other and lower confidence
            return FieldExtraction(value="Other", confidence=min(v.confidence, 0.5))
        return v

# --- Auth & User Schemas ---
class LoginRequest(BaseModel):
    email: str
    password: str

class UserOut(BaseModel):
    id: int
    company_id: int
    company_name: str
    email: str
    full_name: str
    role: RoleEnum

    class Config:
        from_attributes = True

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut

# --- Claim Schemas ---
class ClaimSubmitRequest(BaseModel):
    amount: Decimal = Field(..., gt=0, decimal_places=2)
    expense_date: date
    vendor: str = Field(..., min_length=1, max_length=255)
    category: str = Field(..., min_length=1, max_length=100)
    notes: Optional[str] = None

class ApprovalDecisionRequest(BaseModel):
    action: Literal["APPROVE", "REJECT"]
    reason: Optional[str] = None

class AuditLogOut(BaseModel):
    id: int
    actor_id: int
    actor_name: str
    actor_role: str
    action: str
    from_status: Optional[str]
    to_status: Optional[str]
    details: Optional[str]
    created_at: datetime

class ClaimOut(BaseModel):
    id: int
    company_id: int
    submitter_id: int
    submitter_name: str
    amount: Optional[Decimal]
    expense_date: Optional[date]
    vendor: Optional[str]
    category: Optional[str]
    notes: Optional[str]
    receipt_filename: str
    ai_status: str
    ai_low_confidence_fields: List[str]
    status: ClaimStatus
    rejection_reason: Optional[str]
    created_at: datetime
    updated_at: datetime
    audit_logs: List[AuditLogOut] = []

    class Config:
        from_attributes = True
