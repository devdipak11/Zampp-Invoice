"""Pure rule functions for stage 5 (Vendor check)."""
from __future__ import annotations

import re

from .. import gstin as gst
from ..models import Vendor
from ..pipeline.types import RuleOutcome, fail, passed, warn

BANK_CHANGE_WORDS = re.compile(r"(new|updated?|change[sd]?|revised)\s+(bank|account)|bank\s+details", re.I)


def mask(acct: str) -> str:
    return "••••" + acct[-4:] if acct else ""


def r_ven_01_known(vendor: Vendor | None, how: dict, name: str, gstin: str) -> RuleOutcome:
    if vendor is None:
        closest = how.get("closest")
        hint = f" Closest name on file: {closest} ({how.get('score', 0):.0f}% similar)." if closest else ""
        return fail("R-VEN-01", f"'{name or 'The supplier'}' (GSTIN {gstin or 'not printed'}) is not in the vendor "
                                f"master.{hint} Onboard the vendor before paying.", "critical",
                    name=name, gstin=gstin, closest=closest, score=how.get("score"))
    method = {"gstin": "GSTIN", "name": "name", "alias": "alias"}[how["method"]]
    return passed("R-VEN-01", f"Matched {vendor.legal_name} ({vendor.id}) by {method}"
                              + (f" — {how['score']:.0f}% similar to '{how['matched_on']}'." if method != "GSTIN" else "."),
                  vendor_id=vendor.id, method=how["method"], score=how.get("score"))


def r_ven_02_blocked(vendor: Vendor) -> RuleOutcome:
    if vendor.status == "blocked":
        note = f" {vendor.status_note}" if vendor.status_note else ""
        return fail("R-VEN-02", f"{vendor.legal_name} is blocked in the vendor master.{note}", "critical",
                    vendor_id=vendor.id, status=vendor.status)
    return passed("R-VEN-02", f"{vendor.legal_name} is not blocked.", status=vendor.status)


def r_ven_04_pending(vendor: Vendor) -> RuleOutcome:
    if vendor.status == "pending":
        return fail("R-VEN-04", f"{vendor.legal_name} has not finished onboarding (status: pending).", "high",
                    vendor_id=vendor.id)
    return passed("R-VEN-04", f"Vendor status: {vendor.status}.", status=vendor.status)


def r_gst_04_gstin_master(vendor: Vendor, gstin: str, how: dict) -> RuleOutcome:
    g = gst.normalize(gstin)
    if not g:
        return warn("R-GST-04", f"No GSTIN printed; the master GSTIN {vendor.gstin} will be used.", "low",
                    master=vendor.gstin)
    if g != gst.normalize(vendor.gstin):
        return fail("R-GST-04", f"The invoice shows GSTIN {g}, but {vendor.legal_name}'s GSTIN on file is "
                                f"{vendor.gstin}. Someone may be invoicing under this vendor's name.", "critical",
                    invoice_gstin=g, master_gstin=vendor.gstin)
    return passed("R-GST-04", f"GSTIN matches the vendor master ({vendor.gstin}).", gstin=g)


def r_ven_03_bank(vendor: Vendor, account: str, ifsc: str, notes: str) -> RuleOutcome:
    master_acct = re.sub(r"[^0-9A-Za-z]", "", vendor.bank_account_no or "").upper()
    master_ifsc = (vendor.ifsc or "").upper()
    if not account:
        return passed("R-VEN-03", "No bank details printed on the invoice; payment goes to the account on file "
                                  f"({mask(master_acct)}).", master_account=mask(master_acct))
    ev = dict(invoice_account=mask(account), invoice_ifsc=ifsc, master_account=mask(master_acct),
              master_ifsc=master_ifsc, invoice_account_full=account, master_account_full=master_acct,
              master_bank=vendor.bank_name, contact_phone=vendor.contact_phone, contact_name=vendor.contact_name)
    if account != master_acct or (ifsc and ifsc != master_ifsc):
        flag = BANK_CHANGE_WORDS.search(notes or "")
        if flag:
            ev["invoice_note"] = notes
        return fail("R-VEN-03", f"The invoice asks for payment to account {mask(account)} (IFSC {ifsc or '—'}), but "
                                f"the account on file is {mask(master_acct)} at {vendor.bank_name} ({master_ifsc})."
                                + (" The invoice also asks you to update the bank details." if flag else "")
                                + " Payment is blocked until the change is verified with the vendor by phone.",
                    "critical", **ev)
    return passed("R-VEN-03", f"Bank account {mask(account)} and IFSC match the vendor master.",
                  invoice_account=mask(account), master_account=mask(master_acct))


def r_ven_05_email(vendor: Vendor, email: str) -> RuleOutcome:
    on_file = (vendor.contact_email or "").lower()
    if email and on_file and email != on_file:
        return warn("R-VEN-05", f"The invoice shows {email}; the contact on file is {on_file}. Any email from this "
                                "run goes to the contact on file.", "info", invoice_email=email, on_file=on_file)
    return passed("R-VEN-05", f"Contact on file: {on_file or '—'}.", on_file=on_file)
