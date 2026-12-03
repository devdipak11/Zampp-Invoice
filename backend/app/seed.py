"""Load master data from data/seed and reset the demo."""
from __future__ import annotations

import json
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session, delete, select

from .config import SEED_DIR, get_settings, set_policy
from .db import get_engine, init_db
from .models import (
    Buyer, Draft, GoodsReceipt, Invoice, LLMCall, POConsumption, POLine, PurchaseOrder, Review, Run,
    RuleResult, RunStep, Setting, Vendor,
)


def _load(name: str):
    return json.loads((SEED_DIR / name).read_text(encoding="utf-8"))


def load_masters(session: Session) -> None:
    for model in (GoodsReceipt, POLine, PurchaseOrder, Vendor, Buyer):
        session.exec(delete(model))
    b = _load("buyer.json")
    session.add(Buyer(legal_name=b["legal_name"], gstin=b["gstin"], state_code=b["state_code"], address=b["address"]))
    for v in _load("vendors.json"):
        session.add(Vendor(**{k: v[k] for k in v if k in Vendor.model_fields}))
    po = _load("purchase_orders.json")
    for p in po["purchase_orders"]:
        session.add(PurchaseOrder(
            po_number=p["po_number"], vendor_id=p["vendor_id"], title=p["title"],
            issue_date=date.fromisoformat(p["issue_date"]), currency=p["currency"],
            subtotal=Decimal(p["subtotal"]), tax_total=Decimal(p["tax_total"]), total=Decimal(p["total"]),
            status=p["status"], category=p["category"]))
    for line in po["lines"]:
        session.add(POLine(
            po_number=line["po_number"], line_no=line["line_no"], sku=line["sku"], description=line["description"],
            hsn_sac=line["hsn_sac"], qty=Decimal(line["qty"]), unit=line["unit"],
            unit_price=Decimal(line["unit_price"]), gst_rate=Decimal(line["gst_rate"])))
    for g in _load("grns.json"):
        session.add(GoodsReceipt(grn_id=g["grn_id"], po_number=g["po_number"], line_no=g["line_no"],
                                 qty_received=Decimal(g["qty_received"]),
                                 received_date=date.fromisoformat(g["received_date"])))
    session.commit()


def wipe_runs(session: Session) -> None:
    models = (RuleResult, RunStep, Invoice, POConsumption, Review, Draft, LLMCall, Run)
    if session.get_bind().dialect.name == "postgresql":
        # Restart ids so run numbers (#1, #2 ...) referenced in messages match the demo script after a reset.
        tables = ", ".join(f'"{m.__tablename__}"' for m in models)
        session.exec(text(f"TRUNCATE TABLE {tables} RESTART IDENTITY"))
    else:
        # SQLite integer keys restart at max(id)+1, so emptying the tables restarts numbering at #1.
        for model in models:
            session.exec(delete(model))
    session.commit()


def reset_demo(reset_policy: bool = True) -> None:
    """Wipe runs, consumption, reviews and drafts; restore the seed masters (and the default policy)."""
    init_db()
    with Session(get_engine()) as session:
        wipe_runs(session)
        load_masters(session)
        if reset_policy:
            session.exec(delete(Setting).where(Setting.key == "policy"))
            session.commit()
    if reset_policy:
        set_policy(None)
    storage = Path(get_settings().storage_dir)
    if storage.exists():
        shutil.rmtree(storage, ignore_errors=True)


def seed_if_empty() -> bool:
    init_db()
    with Session(get_engine()) as session:
        if session.exec(select(Vendor)).first() is None:
            load_masters(session)
            return True
    return False


if __name__ == "__main__":
    reset_demo()
    print("Demo data reset: masters loaded, runs cleared.")
