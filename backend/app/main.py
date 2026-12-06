import os
import uuid
import hashlib
from decimal import Decimal
from datetime import date
from typing import List, Optional
from PIL import Image
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import func, text
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import engine, Base, get_db, SessionLocal
from app.models import User, ExpenseClaim, AuditLog, ClaimStatus, RoleEnum
from app.schemas import (
    LoginRequest, TokenResponse, UserOut, ClaimOut, AuditLogOut,
    ClaimSubmitRequest, ApprovalDecisionRequest, ALLOWED_CATEGORIES
)
from app.auth import verify_password, create_access_token, get_current_user
from app.llm_extractor import extract_receipt_data
from app.seed import seed_database

APPROVAL_THRESHOLD_INR = Decimal("5000.00")
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/jpg"}

app = FastAPI(title="Multi-Tenant AI Expense Approval API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def _compute_image_fingerprint(image_path: str) -> str:
    """Computes a 64-bit average perceptual hash (aHash) so re-saved/re-compressed duplicates match."""
    with Image.open(image_path) as img:
        gray = img.convert("L").resize((8, 8), Image.Resampling.LANCZOS)
        pixels = list(gray.getdata())
        avg = sum(pixels) / len(pixels)
        bits = "".join("1" if p >= avg else "0" for p in pixels)
        return f"{int(bits, 2):016x}"

def _compute_combined_hash(file_bytes: bytes, image_path: str) -> str:
    sha = hashlib.sha256(file_bytes).hexdigest()[:32]
    try:
        ahash = _compute_image_fingerprint(image_path)
    except Exception:
        ahash = "0" * 16
    return f"{sha}:{ahash}"

@app.on_event("startup")
def on_startup():
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "postgresql":
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("ALTER TYPE roleenum ADD VALUE IF NOT EXISTS 'SENIOR_MANAGER'"))
    db = SessionLocal()
    try:
        seed_database(db)
        # Backfill receipt_hash for any existing claims uploaded before duplicate tracking was added
        legacy_claims = db.query(ExpenseClaim).filter(ExpenseClaim.receipt_hash.is_(None)).all()
        for c in legacy_claims:
            if c.receipt_path and os.path.exists(c.receipt_path):
                with open(c.receipt_path, "rb") as f:
                    c.receipt_hash = _compute_combined_hash(f.read(), c.receipt_path)
        if legacy_claims:
            db.commit()
    finally:
        db.close()

def _record_audit(
    db: Session,
    claim: ExpenseClaim,
    actor: User,
    action: str,
    from_status: Optional[str],
    to_status: Optional[str],
    details: Optional[str] = None,
):
    log = AuditLog(
        claim_id=claim.id,
        company_id=claim.company_id,
        actor_id=actor.id,
        action=action,
        from_status=from_status,
        to_status=to_status,
        details=details,
    )
    db.add(log)

def _serialize_claim(claim: ExpenseClaim) -> ClaimOut:
    logs_out = [
        AuditLogOut(
            id=l.id,
            actor_id=l.actor_id,
            actor_name=l.actor.full_name if l.actor else f"User #{l.actor_id}",
            actor_role=l.actor.role.value if l.actor else "UNKNOWN",
            action=l.action,
            from_status=l.from_status,
            to_status=l.to_status,
            details=l.details,
            created_at=l.created_at,
        )
        for l in claim.audit_logs
    ]
    return ClaimOut(
        id=claim.id,
        company_id=claim.company_id,
        submitter_id=claim.submitter_id,
        submitter_name=claim.submitter.full_name if claim.submitter else f"User #{claim.submitter_id}",
        amount=claim.amount,
        expense_date=claim.expense_date,
        vendor=claim.vendor,
        category=claim.category,
        notes=claim.notes,
        receipt_filename=claim.receipt_filename,
        ai_status=claim.ai_status,
        ai_low_confidence_fields=claim.ai_low_confidence_fields or [],
        status=claim.status,
        rejection_reason=claim.rejection_reason,
        created_at=claim.created_at,
        updated_at=claim.updated_at,
        audit_logs=logs_out,
    )

def _get_claim_with_tenant_check(claim_id: int, current_user: User, db: Session, lock: bool = False) -> ExpenseClaim:
    query = db.query(ExpenseClaim).filter(ExpenseClaim.id == claim_id)
    if lock:
        query = query.with_for_update()
    claim = query.first()
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found")
    if claim.company_id != current_user.company_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: claim belongs to another company",
        )
    return claim

# --- Auth Endpoints ---
@app.post("/api/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    token = create_access_token(user)
    return TokenResponse(
        access_token=token,
        user=UserOut(
            id=user.id,
            company_id=user.company_id,
            company_name=user.company.name,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
        ),
    )

@app.get("/api/auth/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return UserOut(
        id=current_user.id,
        company_id=current_user.company_id,
        company_name=current_user.company.name,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role,
    )

@app.get("/api/meta/categories", response_model=List[str])
def get_categories(current_user: User = Depends(get_current_user)):
    return ALLOWED_CATEGORIES

# --- Claims & Receipt Upload ---
@app.post("/api/claims/upload", response_model=ClaimOut, status_code=status.HTTP_201_CREATED)
async def upload_receipt(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role == RoleEnum.SENIOR_MANAGER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Senior Managers are not permitted to upload receipts",
        )

    if file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Upload a JPEG, PNG, or WEBP receipt image.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    ext = os.path.splitext(file.filename or "receipt.jpg")[1] or ".jpg"
    stored_name = f"{uuid.uuid4().hex}{ext}"
    stored_path = os.path.join(settings.UPLOAD_DIR, stored_name)

    with open(stored_path, "wb") as f:
        f.write(content)

    combined_hash = _compute_combined_hash(content, stored_path)
    sha_part, ahash_part = combined_hash.split(":", 1)

    # Check both exact byte hash and visual image fingerprint across non-rejected claims in this company
    existing_claims = (
        db.query(ExpenseClaim)
        .filter(
            ExpenseClaim.company_id == current_user.company_id,
            ExpenseClaim.status != ClaimStatus.REJECTED,
            ExpenseClaim.receipt_hash.isnot(None),
        )
        .all()
    )
    for existing in existing_claims:
        parts = (existing.receipt_hash or "").split(":")
        ex_sha = parts[0] if len(parts) > 0 else ""
        ex_ahash = parts[1] if len(parts) > 1 else ""
        if ex_sha == sha_part or (ahash_part != "0" * 16 and ex_ahash == ahash_part):
            if os.path.exists(stored_path):
                os.remove(stored_path)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate receipt image detected: already exists as Claim #{existing.id} ({existing.status.value}).",
            )

    extracted, low_conf_fields, ai_status, raw_dict = extract_receipt_data(
        stored_path, file.filename or stored_name
    )

    parsed_amount = None
    parsed_date = None
    parsed_vendor = None
    parsed_category = None

    if extracted:
        if extracted.amount.value is not None and extracted.amount.value > 0:
            parsed_amount = Decimal(str(round(extracted.amount.value, 2)))
        if extracted.date.value:
            try:
                parsed_date = date.fromisoformat(extracted.date.value)
            except ValueError:
                parsed_date = None
        parsed_vendor = extracted.vendor.value
        parsed_category = extracted.category.value

    # Also block if extracted (vendor, date, amount) already matches a non-rejected claim
    if parsed_vendor and parsed_date and parsed_amount:
        dup_extracted = (
            db.query(ExpenseClaim)
            .filter(
                ExpenseClaim.company_id == current_user.company_id,
                ExpenseClaim.status != ClaimStatus.REJECTED,
                ExpenseClaim.expense_date == parsed_date,
                ExpenseClaim.amount == parsed_amount,
                func.lower(func.trim(ExpenseClaim.vendor)) == parsed_vendor.strip().lower(),
            )
            .first()
        )
        if dup_extracted:
            if os.path.exists(stored_path):
                os.remove(stored_path)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate receipt detected: matches Claim #{dup_extracted.id} ({dup_extracted.vendor}, {dup_extracted.expense_date}, ₹{dup_extracted.amount}).",
            )

    claim = ExpenseClaim(
        company_id=current_user.company_id,
        submitter_id=current_user.id,
        amount=parsed_amount,
        expense_date=parsed_date,
        vendor=parsed_vendor,
        category=parsed_category,
        receipt_filename=file.filename or stored_name,
        receipt_path=stored_path,
        receipt_hash=combined_hash,
        ai_raw_output=raw_dict,
        ai_low_confidence_fields=low_conf_fields,
        ai_status=ai_status,
        status=ClaimStatus.DRAFT,
    )
    db.add(claim)
    db.flush()

    _record_audit(
        db=db,
        claim=claim,
        actor=current_user,
        action="RECEIPT_UPLOADED",
        from_status=None,
        to_status=ClaimStatus.DRAFT.value,
        details=f"AI extraction status: {ai_status}. Low-confidence fields: {low_conf_fields}",
    )
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)

@app.delete("/api/claims/{claim_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft_claim(
    claim_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = _get_claim_with_tenant_check(claim_id, current_user, db, lock=True)

    if claim.submitter_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the claim creator can delete this draft",
        )
    if claim.status != ClaimStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only DRAFT claims can be deleted (current status: {claim.status.value})",
        )

    receipt_path = claim.receipt_path
    db.query(AuditLog).filter(AuditLog.claim_id == claim.id).delete()
    db.delete(claim)
    db.commit()

    if receipt_path and os.path.exists(receipt_path):
        try:
            os.remove(receipt_path)
        except OSError:
            pass

@app.post("/api/claims/{claim_id}/submit", response_model=ClaimOut)
def submit_claim(
    claim_id: int,
    payload: ClaimSubmitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role == RoleEnum.SENIOR_MANAGER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Senior Managers are not permitted to upload or submit claims",
        )

    claim = _get_claim_with_tenant_check(claim_id, current_user, db, lock=True)

    if claim.submitter_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the claim creator can submit this draft",
        )
    if claim.status != ClaimStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot submit claim in status {claim.status.value}",
        )

    clean_vendor = payload.vendor.strip()

    duplicate_claim = (
        db.query(ExpenseClaim)
        .filter(
            ExpenseClaim.company_id == current_user.company_id,
            ExpenseClaim.id != claim.id,
            ExpenseClaim.status != ClaimStatus.REJECTED,
            ExpenseClaim.expense_date == payload.expense_date,
            ExpenseClaim.amount == payload.amount,
            func.lower(func.trim(ExpenseClaim.vendor)) == clean_vendor.lower(),
        )
        .first()
    )
    if duplicate_claim:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate claim detected: Claim #{duplicate_claim.id} for {clean_vendor} on {payload.expense_date} (₹{payload.amount}) already exists ({duplicate_claim.status.value}).",
        )

    old_status = claim.status.value
    claim.amount = payload.amount
    claim.expense_date = payload.expense_date
    claim.vendor = clean_vendor
    claim.category = payload.category.strip()
    claim.notes = payload.notes
    claim.status = ClaimStatus.PENDING_MANAGER

    tier_note = (
        "Requires Manager + Finance approval (>= ₹5,000)"
        if claim.amount >= APPROVAL_THRESHOLD_INR
        else "Requires Manager approval only (< ₹5,000)"
    )

    _record_audit(
        db=db,
        claim=claim,
        actor=current_user,
        action="CLAIM_SUBMITTED",
        from_status=old_status,
        to_status=claim.status.value,
        details=f"Amount: ₹{claim.amount}, Vendor: {claim.vendor}. {tier_note}",
    )
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)

@app.get("/api/claims", response_model=List[ClaimOut])
def list_claims(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claims = (
        db.query(ExpenseClaim)
        .options(joinedload(ExpenseClaim.submitter), joinedload(ExpenseClaim.audit_logs).joinedload(AuditLog.actor))
        .filter(ExpenseClaim.company_id == current_user.company_id)
        .order_by(ExpenseClaim.created_at.desc())
        .all()
    )
    return [_serialize_claim(c) for c in claims]

@app.get("/api/claims/{claim_id}", response_model=ClaimOut)
def get_claim(
    claim_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = _get_claim_with_tenant_check(claim_id, current_user, db, lock=False)
    return _serialize_claim(claim)

@app.get("/api/claims/{claim_id}/receipt")
def get_receipt_image(
    claim_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = _get_claim_with_tenant_check(claim_id, current_user, db, lock=False)
    if not os.path.exists(claim.receipt_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Receipt file missing on disk")
    return FileResponse(claim.receipt_path, filename=claim.receipt_filename)

@app.post("/api/claims/{claim_id}/decision", response_model=ClaimOut)
def decide_claim(
    claim_id: int,
    payload: ApprovalDecisionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = _get_claim_with_tenant_check(claim_id, current_user, db, lock=True)

    if claim.submitter_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-approval is forbidden: you cannot approve or reject your own claim",
        )

    if payload.action == "REJECT" and (not payload.reason or not payload.reason.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A rejection reason is required",
        )

    old_status = claim.status
    new_rejection_reason = claim.rejection_reason

    if old_status == ClaimStatus.PENDING_MANAGER:
        if current_user.role not in (RoleEnum.MANAGER, RoleEnum.SENIOR_MANAGER):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a Manager or Senior Manager can act on a claim awaiting Manager approval",
            )
        approver_label = (
            "Senior Manager"
            if current_user.role == RoleEnum.SENIOR_MANAGER
            else "Manager"
        )
        if payload.action == "REJECT":
            new_status = ClaimStatus.REJECTED
            new_rejection_reason = payload.reason.strip()
            action_label = "MANAGER_REJECTED"
            detail_msg = f"Rejected by {approver_label}: {new_rejection_reason}"
        else:
            if claim.amount is not None and claim.amount >= APPROVAL_THRESHOLD_INR:
                new_status = ClaimStatus.PENDING_FINANCE
                action_label = "MANAGER_APPROVED_ESCALATED"
                detail_msg = f"{approver_label} approved (₹{claim.amount} >= ₹5,000); escalated to Finance"
            else:
                new_status = ClaimStatus.APPROVED
                action_label = "MANAGER_APPROVED_FINAL"
                detail_msg = f"{approver_label} approved (₹{claim.amount} < ₹5,000); claim fully approved"

    elif old_status == ClaimStatus.PENDING_FINANCE:
        if current_user.role != RoleEnum.FINANCE:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Finance can act on a claim awaiting Finance approval",
            )
        if payload.action == "REJECT":
            new_status = ClaimStatus.REJECTED
            new_rejection_reason = payload.reason.strip()
            action_label = "FINANCE_REJECTED"
            detail_msg = f"Rejected by Finance: {new_rejection_reason}"
        else:
            new_status = ClaimStatus.APPROVED
            action_label = "FINANCE_APPROVED_FINAL"
            detail_msg = f"Finance approved (₹{claim.amount}); claim fully approved"

    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Claim cannot be acted upon in current state: {old_status.value}",
        )

    # Atomic compare-and-set transition prevents double-approval across both Postgres and SQLite
    updated_rows = (
        db.query(ExpenseClaim)
        .filter(
            ExpenseClaim.id == claim.id,
            ExpenseClaim.company_id == current_user.company_id,
            ExpenseClaim.status == old_status,
        )
        .update(
            {
                ExpenseClaim.status: new_status,
                ExpenseClaim.rejection_reason: new_rejection_reason,
            },
            synchronize_session=False,
        )
    )
    if updated_rows != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Claim was already acted upon concurrently",
        )

    _record_audit(
        db=db,
        claim=claim,
        actor=current_user,
        action=action_label,
        from_status=old_status.value,
        to_status=new_status.value,
        details=detail_msg,
    )
    db.commit()
    db.expire(claim)
    db.refresh(claim)
    return _serialize_claim(claim)