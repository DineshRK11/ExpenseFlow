import enum
from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, String, Numeric, DateTime, ForeignKey, Enum, Text, JSON, Date
)
from sqlalchemy.orm import relationship
from app.database import Base

class RoleEnum(str, enum.Enum):
    EMPLOYEE = "EMPLOYEE"
    MANAGER = "MANAGER"
    SENIOR_MANAGER = "SENIOR_MANAGER"
    FINANCE = "FINANCE"

class ClaimStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    PENDING_MANAGER = "PENDING_MANAGER"
    PENDING_FINANCE = "PENDING_FINANCE"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"

class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    users = relationship("User", back_populates="company")
    claims = relationship("ExpenseClaim", back_populates="company")

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(120), nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(Enum(RoleEnum), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    company = relationship("Company", back_populates="users")
    claims = relationship("ExpenseClaim", back_populates="submitter", foreign_keys="ExpenseClaim.submitter_id")

class ExpenseClaim(Base):
    __tablename__ = "expense_claims"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    submitter_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    amount = Column(Numeric(12, 2), nullable=True)
    expense_date = Column(Date, nullable=True)
    vendor = Column(String(255), nullable=True)
    category = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)

    receipt_filename = Column(String(255), nullable=False)
    receipt_path = Column(String(512), nullable=False)
    receipt_hash = Column(String(64), nullable=True, index=True)

    # AI Extraction metadata
    ai_raw_output = Column(JSON, nullable=True)
    ai_low_confidence_fields = Column(JSON, default=list)
    ai_status = Column(String(50), default="PENDING")  # SUCCESS, PARTIAL, FAILED

    status = Column(Enum(ClaimStatus), default=ClaimStatus.DRAFT, nullable=False, index=True)
    rejection_reason = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    company = relationship("Company", back_populates="claims")
    submitter = relationship("User", back_populates="claims", foreign_keys=[submitter_id])
    audit_logs = relationship("AuditLog", back_populates="claim", order_by="AuditLog.created_at.asc()")

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    claim_id = Column(Integer, ForeignKey("expense_claims.id"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    action = Column(String(100), nullable=False)
    from_status = Column(String(50), nullable=True)
    to_status = Column(String(50), nullable=True)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    claim = relationship("ExpenseClaim", back_populates="audit_logs")
    actor = relationship("User")