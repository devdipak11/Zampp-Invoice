"""SQLModel tables. Money columns store exact Decimals as strings so SQLite and Postgres agree."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import JSON, Column, String, Text, TypeDecorator
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Money(TypeDecorator):
    """Exact decimal stored as text. Never a float."""

    impl = String(32)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        return f"{Decimal(str(value)):.2f}" if not isinstance(value, Decimal) else f"{value:.2f}"

    def process_result_value(self, value: Any, dialect: Any) -> Decimal | None:
        return None if value is None else Decimal(value)


class Qty(TypeDecorator):
    impl = String(32)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        return None if value is None else str(Decimal(str(value)).normalize())

    def process_result_value(self, value: Any, dialect: Any) -> Decimal | None:
        return None if value is None else Decimal(value)


def money_col(nullable: bool = True) -> Any:
    return Field(default=None, sa_column=Column(Money(), nullable=nullable))


def json_col(default: Any = None) -> Any:
    factory = (lambda: list(default)) if isinstance(default, list) else (lambda: dict(default or {}))
    return Field(default_factory=factory, sa_column=Column(JSON))


class Buyer(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    legal_name: str
    gstin: str
    state_code: str
    address: str = ""


class Vendor(SQLModel, table=True):
    id: str = Field(primary_key=True)
    legal_name: str
    aliases: list[str] = json_col([])
    gstin: str
    pan: str
    state_code: str
    address: str = ""
    bank_name: str = ""
    bank_account_no: str = ""
    ifsc: str = ""
    contact_name: str = ""
    contact_email: str = ""
    contact_phone: str = ""
    status: str = "approved"  # approved | blocked | pending
    status_note: str = ""
    payment_terms_days: int = 30
    category: str = "goods"  # goods | services


class PurchaseOrder(SQLModel, table=True):
    po_number: str = Field(primary_key=True)
    vendor_id: str = Field(index=True)
    title: str = ""
    issue_date: date
    currency: str = "INR"
    subtotal: Optional[Decimal] = money_col()
    tax_total: Optional[Decimal] = money_col()
    total: Optional[Decimal] = money_col()
    status: str = "open"  # open | closed
    category: str = "goods"


class POLine(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    po_number: str = Field(index=True)
    line_no: int
    sku: str = ""
    description: str
    hsn_sac: str = ""
    qty: Optional[Decimal] = Field(default=None, sa_column=Column(Qty()))
    unit: str = "nos"
    unit_price: Optional[Decimal] = money_col()
    gst_rate: Optional[Decimal] = Field(default=None, sa_column=Column(Qty()))


class GoodsReceipt(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    grn_id: str = Field(index=True)
    po_number: str = Field(index=True)
    line_no: int
    qty_received: Optional[Decimal] = Field(default=None, sa_column=Column(Qty()))
    received_date: date


class Run(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    file_name: str
    file_hash: str = Field(default="", index=True)
    stored_path: str = ""
    file_size: int = 0
    pages: int = 0
    doc_kind: str | None = None  # text_pdf | scanned | mixed
    status: str = "queued"  # queued | running | completed | failed
    decision: str | None = None  # machine decision
    final_decision: str | None = None  # after any human review
    severity: str | None = None  # critical | high | normal (for review ordering)
    reason_codes: list[str] = json_col([])
    review_question: str | None = Field(default=None, sa_column=Column(Text))
    suggested_action: str | None = Field(default=None, sa_column=Column(Text))
    suggested_po: str | None = None
    summary: str | None = Field(default=None, sa_column=Column(Text))
    summary_source: str | None = None  # llm | template
    extraction_source: str | None = None  # live | cache | cache_bootstrap
    llm_provider: str | None = None
    policy_version: str | None = None
    vendor_id: str | None = Field(default=None, index=True)
    vendor_name: str | None = None
    invoice_number: str | None = None
    total: Optional[Decimal] = money_col()
    tokens_in: int = 0
    tokens_out: int = 0
    error: str | None = Field(default=None, sa_column=Column(Text))
    source: str = "upload"  # upload | demo | api | email
    scenario: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None


class RunStep(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    run_id: int = Field(index=True)
    stage: str
    order: int
    label: str
    status: str = "pending"  # pending | running | passed | warned | failed | skipped
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None
    summary: str | None = Field(default=None, sa_column=Column(Text))
    output: dict = json_col({})
    notes: str | None = Field(default=None, sa_column=Column(Text))


class RuleResult(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    run_id: int = Field(index=True)
    rule_id: str = Field(index=True)
    title: str = ""
    stage: str
    outcome: str  # pass | warn | fail
    severity: str  # info | low | high | critical
    message: str = Field(sa_column=Column(Text))
    evidence: dict = json_col({})


class Invoice(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    run_id: int = Field(index=True, unique=True)
    vendor_id: str | None = Field(default=None, index=True)
    invoice_number: str | None = None
    invoice_number_norm: str | None = Field(default=None, index=True)
    invoice_date: date | None = None
    due_date: date | None = None
    po_number: str | None = None
    po_inferred: bool = False
    subtotal: Optional[Decimal] = money_col()
    tax_total: Optional[Decimal] = money_col()
    total: Optional[Decimal] = money_col()
    currency: str = "INR"
    bank_account_no: str | None = None
    extraction: dict = json_col({})


class POConsumption(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    po_number: str = Field(index=True)
    run_id: int = Field(index=True)
    amount: Optional[Decimal] = money_col(nullable=False)
    kind: str = "auto"  # auto | human
    created_at: datetime = Field(default_factory=utcnow)


class Review(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    run_id: int = Field(index=True)
    reviewer_name: str
    action: str  # approve | reject | request_info | confirm_po
    note: str = Field(sa_column=Column(Text))
    confirmed_po: str | None = None
    approved_amount: Optional[Decimal] = money_col()
    created_at: datetime = Field(default_factory=utcnow)


class Draft(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    run_id: int = Field(index=True)
    kind: str  # vendor_email | erp_payload
    purpose: str = ""  # needs_info | rejection | bank_verification | duplicate_notice | approval
    to: str | None = None
    subject: str | None = None
    body: str = Field(default="", sa_column=Column(Text))
    created_at: datetime = Field(default_factory=utcnow)


class LLMCall(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    run_id: int | None = Field(default=None, index=True)
    provider: str
    model: str = ""
    purpose: str  # extract | explain
    status: str  # ok | rate_limited | error | schema_retry
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    error: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=utcnow)


class Setting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: dict = json_col({})
