# Rules

Generated from `backend/app/rules/catalog.py` (the same table drives the UI tooltips).
Every rule returns `pass`, `warn` or `fail` with a severity, a plain-English message and evidence. `decide.py` maps
outcomes to a decision in the precedence order of `docs/PROCESS_MAP.md`. Unit tests: `backend/tests/test_rules.py`.

| ID | Stage | Check | What it checks | Effect on the decision | Why it matters |
|---|---|---|---|---|---|
| `R-DOC-00` | receive | Readable PDF | The file is a PDF that can be opened (not corrupt, not password-protected, not empty). | Fail → NEEDS_REVIEW; warning → note | Nothing downstream can be trusted if the document itself cannot be read. |
| `R-DOC-01` | extract | Tax invoice | The document is a tax invoice, not a proforma, quotation, statement or credit note. | Fail → REJECTED | Only a tax invoice creates a payable and lets you claim GST input credit. |
| `R-DOC-02` | read | Page limit | Documents longer than the page limit are read up to the limit. | Fail → NEEDS_REVIEW; warning → note | Keeps cost and latency bounded; invoices rarely run past a few pages. |
| `R-EXT-01` | validate | Critical fields present | Vendor name, invoice number, invoice date and total are printed on the invoice. | Fail → NEEDS_INFO | Without them the invoice cannot be booked or checked for duplicates; only the vendor can fix it. |
| `R-EXT-02` | validate | Confident reading | Each critical field was read with confidence at or above the policy threshold. | Fail or high warning → NEEDS_REVIEW | A misread total or number is the most expensive extraction error; a human confirms it. |
| `R-VAL-01` | validate | Line maths | Quantity × rate equals the line amount on every line (± rounding). | Fail → NEEDS_REVIEW; warning → note | Catches typos, misreads and padded lines. |
| `R-VAL-02` | validate | Lines add up | The line amounts add up to the subtotal (± rounding). | Fail → NEEDS_REVIEW; warning → note | A missing or extra line shows up here; it is also a cross-check on the extraction. |
| `R-VAL-03` | validate | Total adds up | Subtotal plus tax equals the invoice total (± rounding). | Fail → NEEDS_REVIEW; warning → note | A misread total fails this check, so a reading error cannot slip through to payment. |
| `R-VAL-04` | validate | Dates make sense | The invoice date is readable and not in the future; the due date is not before it. | Fail → NEEDS_REVIEW; warning → note | Future-dated or stale invoices are a common sign of error or abuse. |
| `R-VAL-05` | validate | Billed to us | The invoice is addressed to our GSTIN. | Fail → NEEDS_REVIEW; warning → note | An invoice billed to another entity cannot be paid or used for input tax credit. |
| `R-GST-01` | validate | Valid vendor GSTIN | The GSTIN on the invoice has the right format and a correct check digit. | Fail → NEEDS_REVIEW; warning → note | An invalid GSTIN means no input tax credit, and is often a misread or a fake invoice. |
| `R-GST-02` | validate | Correct GST type | Same-state supply charges CGST + SGST (split equally); inter-state supply charges IGST. | Fail → NEEDS_REVIEW; warning → note | Tax charged under the wrong head cannot be claimed and must be re-invoiced. |
| `R-GST-03` | validate | GST amount | Tax charged equals the sum of each line's taxable value × its GST rate (± rounding). | Fail → NEEDS_REVIEW; warning → note | Over-charged GST is cash out of the door until it is corrected. |
| `R-GST-04` | vendor | GSTIN matches master | The GSTIN on the invoice is the one held in the vendor master. | Fail → NEEDS_REVIEW (critical) | A different GSTIN under a known vendor's name is a classic impersonation signal. |
| `R-VEN-01` | vendor | Known vendor | The vendor matches the vendor master by GSTIN, name or alias. | Fail → NEEDS_REVIEW (critical) | Paying an unregistered vendor bypasses onboarding checks (KYC, bank verification). |
| `R-VEN-02` | vendor | Vendor not blocked | The vendor's status in the master is not 'blocked'. | Fail → REJECTED | Blocked vendors must not be paid until the block is lifted. |
| `R-VEN-03` | vendor | Bank details match | The bank account and IFSC printed on the invoice match the vendor master. | Fail → NEEDS_REVIEW (critical) | Changed bank details on an invoice are the classic business-email-compromise fraud. |
| `R-VEN-04` | vendor | Vendor approved | The vendor has completed onboarding (status 'approved'). | Fail → NEEDS_REVIEW; warning → note | Vendors still in onboarding have not had their documents and bank verified. |
| `R-VEN-05` | vendor | Contact on file | Whether the email printed on the invoice matches the contact on file. | Fail → NEEDS_REVIEW; warning → note | Replies always go to the contact on file, never to an address printed on the invoice. |
| `R-DUP-01` | duplicates | New file | This exact file (same SHA-256 fingerprint) has not been processed before. | Fail → REJECTED | The same PDF forwarded twice is the simplest way to pay twice. |
| `R-DUP-02` | duplicates | Not a resent copy | No earlier invoice from this vendor has the same total (± ₹1), a date within the window and a near-identical invoice number. | Fail → REJECTED | Vendors resend invoices (often re-scanned or re-typed) when chasing payment. |
| `R-DUP-03` | duplicates | Unique invoice number | No earlier invoice from this vendor has the same invoice number. | Fail → REJECTED | Invoice numbers are unique per vendor per financial year under GST. |
| `R-DUP-04` | duplicates | Possible duplicate | Same vendor and total within the window but a different invoice number. | Fail or high warning → NEEDS_REVIEW | Could be a legitimate repeat order or a duplicate; a human decides. |
| `R-PO-01` | match | Purchase order | The invoice quotes an open purchase order of this vendor (or one can be inferred). | Fail → NEEDS_REVIEW; warning → note | PO-less spend is a classic leakage point; policy requires a PO for every invoice. |
| `R-PO-02` | match | Prices match PO | Each line's unit price is within tolerance of the PO price (the lower of % and ₹ limits). | Fail → NEEDS_REVIEW; warning → note | Stops silent price creep while allowing trivial rounding differences. |
| `R-PO-03` | match | Quantities received | Goods: billed quantity ≤ quantity received (GRN). Services: ≤ quantity on the PO. | Fail → NEEDS_REVIEW; warning → note | You should only pay for what actually arrived (three-way match). |
| `R-PO-04` | match | Within PO balance | Previously billed plus this invoice stays within the PO total (+ allowed over-billing). | Fail → NEEDS_REVIEW; warning → note | Split invoices can over-bill a PO in a way no single invoice reveals. |
| `R-PO-05` | match | PO confirmed | The PO was quoted on the invoice rather than inferred by the system. | Fail or high warning → NEEDS_REVIEW | An inferred PO is a suggestion; a human confirms it with one click. |
| `R-PO-06` | match | Lines match PO | Every invoice line corresponds to a line on the PO. | Fail → NEEDS_REVIEW; warning → note | Items that were never ordered should not be paid automatically. |
| `R-APR-01` | decide | Auto-approval limit | The invoice total is at or below the auto-approval ceiling. | Fail or high warning → NEEDS_REVIEW | Large payments always get a human look, even when everything matches. |
| `R-SYS-01` | system | System check | Every stage of the pipeline completed. | Fail → NEEDS_REVIEW; warning → note | When the system cannot finish its checks, a person must look instead of the invoice passing. |
