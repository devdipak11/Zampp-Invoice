"""Shared data structures for the pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..rules.catalog import RULES


@dataclass
class RuleOutcome:
    rule_id: str
    outcome: str  # pass | warn | fail
    severity: str  # info | low | high | critical
    message: str
    evidence: dict = field(default_factory=dict)
    stage: str = ""

    def __post_init__(self):
        if not self.stage:
            self.stage = RULES.get(self.rule_id, {}).get("stage", "")

    @property
    def title(self) -> str:
        return RULES.get(self.rule_id, {}).get("title", self.rule_id)

    def as_dict(self) -> dict:
        return {"rule_id": self.rule_id, "title": self.title, "stage": self.stage, "outcome": self.outcome,
                "severity": self.severity, "message": self.message, "evidence": self.evidence}


def passed(rule_id: str, message: str, **evidence: Any) -> RuleOutcome:
    return RuleOutcome(rule_id, "pass", "info", message, evidence)


def warn(rule_id: str, message: str, severity: str = "low", **evidence: Any) -> RuleOutcome:
    return RuleOutcome(rule_id, "warn", severity, message, evidence)


def fail(rule_id: str, message: str, severity: str = "high", **evidence: Any) -> RuleOutcome:
    return RuleOutcome(rule_id, "fail", severity, message, evidence)


@dataclass
class StageOutcome:
    summary: str
    rules: list[RuleOutcome] = field(default_factory=list)
    output: dict = field(default_factory=dict)
    halt: bool = False  # stop running the remaining checking stages
    halt_reason: str = ""

    @property
    def status(self) -> str:
        if any(r.outcome == "fail" for r in self.rules):
            return "failed"
        if any(r.outcome == "warn" for r in self.rules):
            return "warned"
        return "passed"


@dataclass
class NLine:
    index: int
    description: str
    hsn_sac: str
    qty: Decimal | None
    unit: str
    unit_price: Decimal | None
    amount: Decimal | None
    gst_rate: Decimal | None


@dataclass
class NormalizedInvoice:
    document_type: str
    vendor_name: str
    vendor_gstin: str
    vendor_email: str
    bill_to_name: str
    bill_to_gstin: str
    invoice_number: str
    invoice_number_norm: str
    invoice_date: date | None
    invoice_date_raw: str
    due_date: date | None
    po_reference: str
    lines: list[NLine]
    subtotal: Decimal | None
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    tax_total: Decimal | None
    total: Decimal | None
    bank_account_no: str
    bank_ifsc: str
    notes: str
    confidence: dict[str, float]

    def as_dict(self) -> dict:
        def c(v):
            if isinstance(v, Decimal):
                return f"{v:.2f}"
            if isinstance(v, date):
                return v.isoformat()
            return v

        d = {k: c(v) for k, v in self.__dict__.items() if k != "lines"}
        d["lines"] = [{k: c(v) for k, v in ln.__dict__.items()} for ln in self.lines]
        return d


@dataclass
class RunContext:
    run_id: int
    file_path: Path
    file_name: str
    policy: dict
    source: str = "upload"
    simulate: bool = False  # policy what-if: no writes, history limited to earlier runs
    # Receive / read
    file_bytes: bytes = b""
    file_hash: str = ""
    pages: int = 0
    pages_read: int = 0
    doc_kind: str | None = None
    page_sizes: list[tuple[float, float]] = field(default_factory=list)
    # Extract
    extraction: dict | None = None
    extraction_source: str | None = None
    llm_provider: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    # Validate
    inv: NormalizedInvoice | None = None
    # Vendor
    vendor: Any = None  # models.Vendor
    vendor_match: dict = field(default_factory=dict)
    # Duplicates
    duplicate_of: int | None = None
    # Match
    po: Any = None  # models.PurchaseOrder
    po_inferred: bool = False
    match: dict = field(default_factory=dict)
    # Decide / explain
    rules: list[RuleOutcome] = field(default_factory=list)
    decision: Any = None  # decide.Decision
    errors: list[str] = field(default_factory=list)
