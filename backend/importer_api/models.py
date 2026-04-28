import uuid
from sqlalchemy import (
    Column, String, Text, Date, DateTime, SmallInteger,
    ForeignKey, func, Index, BigInteger, Numeric  # DateTime instead of Timestamp, Numeric instead of Decimal
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, relationship

class Base(DeclarativeBase):
    """Base class for all models."""
    pass

# --- This model REPRESENTS your existing 'users' table ---
# We need to define it so SQLAlchemy understands the relationship
class User(Base):
    __tablename__ = "users"
    
    # This MUST match your screenshot: bigint
    id = Column(BigInteger, primary_key=True)
    email = Column(String(191), unique=True, nullable=False)
    
    # Tell SQLAlchemy this table already exists
    __table_args__ = {'extend_existing': True} 
    
    # Define the relationships so you can use user.credit_reports
    credit_reports = relationship("AnnualCreditReport", back_populates="user")
    account_histories = relationship("AnnualCreditReportAccountHistory", back_populates="user")


class AnnualCreditReport(Base):
    __tablename__ = "annual_credit_report"

    # NEW: Sequential integer ID (for display)
    id = Column(BigInteger, primary_key=True, autoincrement=True)  # 1, 2, 3...

    # OLD: UUID becomes report_id
    report_id = Column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False, index=True)

    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)
    user_type = Column(String(255), nullable=True)
    bureau = Column(String(50), index=True)
    report_date = Column(Date)
    
    # --- THIS IS THE FIX ---
    # We remove 'index=True' because it's already defined in __table_args__
    slug = Column(String(255), nullable=True)
    # -----------------------

    personal_info = Column(JSONB)
    public_records = Column(JSONB)
    inquiries = Column(JSONB)

    pdf_md = Column(Text)
    pageindex_tree = Column(JSONB)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)

    # Relationships
    user = relationship("User", back_populates="credit_reports")
    accounts = relationship(
        "AnnualCreditReportAccountHistory",
        back_populates="credit_report",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index('ix_annual_credit_report_slug', 'slug'), # <-- This is the correct place for it
    )

class AnnualCreditReportAccountHistory(Base):
    __tablename__ = "annual_credit_report_account_history"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # CHANGE: Now references the integer id
    credit_report_id = Column(
        BigInteger,
        ForeignKey("annual_credit_report.id"),  # ← Now Integer, not UUID
        nullable=False,
        index=True
    )

    user_id = Column(BigInteger, ForeignKey("users.id"), nullable=False, index=True)

    furnisher_name = Column(String(255), index=True)
    account_number = Column(String(100), index=True)
    account_type = Column(String(100))
    account_status = Column(String(100))
    date_opened = Column(Date, nullable=True)
    
    balance = Column(Numeric(10, 2), nullable=True)
    credit_limit = Column(Numeric(10, 2), nullable=True)
    monthly_payment = Column(Numeric(10, 2), nullable=True)
    past_due = Column(Numeric(10, 2), nullable=True)
    
    payment_history = Column(JSONB, nullable=True)
    bureau_dispute_status = Column(SmallInteger, default=0)
    creditor_dispute_status = Column(SmallInteger, default=0)
    raw_account_json = Column(JSONB, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)

    # --- Relationships ---
    credit_report = relationship("AnnualCreditReport", back_populates="accounts")
    user = relationship("User", back_populates="account_histories")

    __table_args__ = (
        Index('ix_account_history_user_furnisher', 'user_id', 'furnisher_name'),
    )