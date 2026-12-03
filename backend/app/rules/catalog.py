"""Every rule the pipeline runs: stable ID, what it checks, the stage, and why it matters.

This table drives docs/RULES.md, the reason-chip tooltips in the UI and the "top hold reasons" chart labels.
"""
from __future__ import annotations

RULES: dict[str, dict] = {
    # --- document ---------------------------------------------------------------------------------------
    "R-DOC-00": dict(stage="receive", title="Readable PDF", short="Unreadable file",
                     checks="The file is a PDF that can be opened (not corrupt, not password-protected, not empty).",
                     why="Nothing downstream can be trusted if the document itself cannot be read."),
    "R-DOC-01": dict(stage="extract", title="Tax invoice", short="Not a tax invoice",
                     checks="The document is a tax invoice, not a proforma, quotation, statement or credit note.",
                     why="Only a tax invoice creates a payable and lets you claim GST input credit."),
    "R-DOC-02": dict(stage="read", title="Page limit", short="Long document",
                     checks="Documents longer than the page limit are read up to the limit.",
                     why="Keeps cost and latency bounded; invoices rarely run past a few pages."),
    # --- extraction ---------------------------------------------------------------------------------------
    "R-EXT-01": dict(stage="validate", title="Critical fields present", short="Missing invoice details",
                     checks="Vendor name, invoice number, invoice date and total are printed on the invoice.",
                     why="Without them the invoice cannot be booked or checked for duplicates; only the vendor can fix it."),
    "R-EXT-02": dict(stage="validate", title="Confident reading", short="Unclear reading",
                     checks="Each critical field was read with confidence at or above the policy threshold.",
                     why="A misread total or number is the most expensive extraction error; a human confirms it."),
    # --- arithmetic -------------------------------------------------------------------------------------
    "R-VAL-01": dict(stage="validate", title="Line maths", short="Line maths wrong",
                     checks="Quantity × rate equals the line amount on every line (± rounding).",
                     why="Catches typos, misreads and padded lines."),
    "R-VAL-02": dict(stage="validate", title="Lines add up", short="Lines don't add up",
                     checks="The line amounts add up to the subtotal (± rounding).",
                     why="A missing or extra line shows up here; it is also a cross-check on the extraction."),
    "R-VAL-03": dict(stage="validate", title="Total adds up", short="Total doesn't add up",
                     checks="Subtotal plus tax equals the invoice total (± rounding).",
                     why="A misread total fails this check, so a reading error cannot slip through to payment."),
    "R-VAL-04": dict(stage="validate", title="Dates make sense", short="Date problem",
                     checks="The invoice date is readable and not in the future; the due date is not before it.",
                     why="Future-dated or stale invoices are a common sign of error or abuse."),
    "R-VAL-05": dict(stage="validate", title="Billed to us", short="Billed to another entity",
                     checks="The invoice is addressed to our GSTIN.",
                     why="An invoice billed to another entity cannot be paid or used for input tax credit."),
    # --- GST ------------------------------------------------------------------------------------------------
    "R-GST-01": dict(stage="validate", title="Valid vendor GSTIN", short="Invalid GSTIN",
                     checks="The GSTIN on the invoice has the right format and a correct check digit.",
                     why="An invalid GSTIN means no input tax credit, and is often a misread or a fake invoice."),
    "R-GST-02": dict(stage="validate", title="Correct GST type", short="Wrong GST type",
                     checks="Same-state supply charges CGST + SGST (split equally); inter-state supply charges IGST.",
                     why="Tax charged under the wrong head cannot be claimed and must be re-invoiced."),
    "R-GST-03": dict(stage="validate", title="GST amount", short="GST amount wrong",
                     checks="Tax charged equals the sum of each line's taxable value × its GST rate (± rounding).",
                     why="Over-charged GST is cash out of the door until it is corrected."),
    "R-GST-04": dict(stage="vendor", title="GSTIN matches master", short="GSTIN differs from master",
                     checks="The GSTIN on the invoice is the one held in the vendor master.",
                     why="A different GSTIN under a known vendor's name is a classic impersonation signal."),
    # --- vendor ---------------------------------------------------------------------------------------------
    "R-VEN-01": dict(stage="vendor", title="Known vendor", short="Unknown vendor",
                     checks="The vendor matches the vendor master by GSTIN, name or alias.",
                     why="Paying an unregistered vendor bypasses onboarding checks (KYC, bank verification)."),
    "R-VEN-02": dict(stage="vendor", title="Vendor not blocked", short="Blocked vendor",
                     checks="The vendor's status in the master is not 'blocked'.",
                     why="Blocked vendors must not be paid until the block is lifted."),
    "R-VEN-03": dict(stage="vendor", title="Bank details match", short="Bank details changed",
                     checks="The bank account and IFSC printed on the invoice match the vendor master.",
                     why="Changed bank details on an invoice are the classic business-email-compromise fraud."),
    "R-VEN-04": dict(stage="vendor", title="Vendor approved", short="Vendor pending approval",
                     checks="The vendor has completed onboarding (status 'approved').",
                     why="Vendors still in onboarding have not had their documents and bank verified."),
    "R-VEN-05": dict(stage="vendor", title="Contact on file", short="Different email on invoice",
                     checks="Whether the email printed on the invoice matches the contact on file.",
                     why="Replies always go to the contact on file, never to an address printed on the invoice."),
    # --- duplicates -----------------------------------------------------------------------------------------
    "R-DUP-01": dict(stage="duplicates", title="New file", short="Same file already processed",
                     checks="This exact file (same SHA-256 fingerprint) has not been processed before.",
                     why="The same PDF forwarded twice is the simplest way to pay twice."),
    "R-DUP-02": dict(stage="duplicates", title="Not a resent copy", short="Resent duplicate",
                     checks="No earlier invoice from this vendor has the same total (± ₹1), a date within the window "
                            "and a near-identical invoice number.",
                     why="Vendors resend invoices (often re-scanned or re-typed) when chasing payment."),
    "R-DUP-03": dict(stage="duplicates", title="Unique invoice number", short="Invoice number already used",
                     checks="No earlier invoice from this vendor has the same invoice number.",
                     why="Invoice numbers are unique per vendor per financial year under GST."),
    "R-DUP-04": dict(stage="duplicates", title="Possible duplicate", short="Possible duplicate",
                     checks="Same vendor and total within the window but a different invoice number.",
                     why="Could be a legitimate repeat order or a duplicate; a human decides."),
    # --- PO / receipt ---------------------------------------------------------------------------------------
    "R-PO-01": dict(stage="match", title="Purchase order", short="No usable PO",
                    checks="The invoice quotes an open purchase order of this vendor (or one can be inferred).",
                    why="PO-less spend is a classic leakage point; policy requires a PO for every invoice."),
    "R-PO-02": dict(stage="match", title="Prices match PO", short="Price above PO",
                    checks="Each line's unit price is within tolerance of the PO price (the lower of % and ₹ limits).",
                    why="Stops silent price creep while allowing trivial rounding differences."),
    "R-PO-03": dict(stage="match", title="Quantities received", short="Billed more than received",
                    checks="Goods: billed quantity ≤ quantity received (GRN). Services: ≤ quantity on the PO.",
                    why="You should only pay for what actually arrived (three-way match)."),
    "R-PO-04": dict(stage="match", title="Within PO balance", short="Over-billing on PO",
                    checks="Previously billed plus this invoice stays within the PO total (+ allowed over-billing).",
                    why="Split invoices can over-bill a PO in a way no single invoice reveals."),
    "R-PO-05": dict(stage="match", title="PO confirmed", short="PO to confirm",
                    checks="The PO was quoted on the invoice rather than inferred by the system.",
                    why="An inferred PO is a suggestion; a human confirms it with one click."),
    "R-PO-06": dict(stage="match", title="Lines match PO", short="Line not on PO",
                    checks="Every invoice line corresponds to a line on the PO.",
                    why="Items that were never ordered should not be paid automatically."),
    # --- approval ---------------------------------------------------------------------------------------------
    "R-APR-01": dict(stage="decide", title="Auto-approval limit", short="Above approval limit",
                     checks="The invoice total is at or below the auto-approval ceiling.",
                     why="Large payments always get a human look, even when everything matches."),
    "R-SYS-01": dict(stage="system", title="System check", short="System error",
                     checks="Every stage of the pipeline completed.",
                     why="When the system cannot finish its checks, a person must look instead of the invoice passing."),
}


def title(rule_id: str) -> str:
    return RULES.get(rule_id, {}).get("title", rule_id)


def short(rule_id: str) -> str:
    return RULES.get(rule_id, {}).get("short", rule_id)
