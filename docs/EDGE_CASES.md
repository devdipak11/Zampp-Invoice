# Edge cases

Each scenario file is in `data/invoices/` (see `MANIFEST.json`). All are covered by `backend/tests/test_golden.py`,
run in order after a reset.

## Headline cases (EC1–EC4)

### EC1 — Split billing over-runs a blanket PO (`03` then `04`)
- **Scenario.** Apex Freight bills 12 of 20 trips on blanket PO-4520 (₹2,55,360, 60%), then 11 more (₹2,34,080).
- **Why it's realistic.** Freight and logistics vendors bill per shipment against a blanket PO. Each invoice looks fine on its own; the over-billing only appears when you add them up.
- **Expected.** 03 `AUTO_APPROVED` and consumes 60% of the PO. 04 `NEEDS_REVIEW`: "Invoice bills ₹2,34,080.00 but only ₹1,70,240.00 remains on PO-4520. Approve the full amount, approve ₹1,70,240.00 only, or reject?"
- **How.** `R-PO-04` sums approved consumption (`POConsumption`) plus this invoice against the PO total + 1% allowance. The review card offers *Approve ₹1,70,240 only*; the ERP payload then records ₹63,840 withheld and the PO shows 100% consumed.

### EC2 — Phone-scanned invoice with no PO reference (`05`)
- **Scenario.** Kaveri Office Supplies sends a skewed, noisy, image-only scan with one bundled line, "Office stationery as per order", and no PO number. Kaveri has three open POs.
- **Why it's realistic.** Small suppliers send phone scans of paper invoices and rarely quote PO numbers.
- **Expected.** `NEEDS_REVIEW` suggesting PO-4533 with score 0.93 (amount equals its balance, descriptions match, PO issued before the invoice); next best PO-4530 at 0.54. One click confirms it.
- **How.** The vision model reads the scan (no OCR step). `R-PO-05` scores every open PO of the vendor; a suggestion needs ≥ 0.75 and a 0.15 lead. The bundled line is matched against the PO's taxable value rather than invented line by line. Confirming writes consumption and clears `po_inferred`.

### EC3 — The same invoice resent as a re-scan (`06`, after `01`)
- **Scenario.** Invoice 01, printed, stamped "PAYMENT REMINDER / 2ND COPY", re-scanned, with the number written `SGP-26-27-142` instead of `SGP/26-27/0142`.
- **Why it's realistic.** Vendors chase late payments by resending; duplicate payment is one of the most common AP losses. A re-scan defeats file-hash checks and a re-typed number defeats exact matching.
- **Expected.** `REJECTED`, linked to run #1: same vendor, same amount, same date, numbers 95% similar.
- **How.** `R-DUP-02` requires every signal to agree. If only vendor + amount + window agree, it is a *possible* duplicate (`R-DUP-04`) and goes to a human — so a genuine repeat order is never rejected automatically.

### EC4 — Changed bank details (`07`)
- **Scenario.** Orion Electricals' invoice matches PO-4540 and its goods receipt perfectly, but asks for payment to a new Yes Bank account, with the note "Kindly update our new bank details", and prints a different email address.
- **Why it's realistic.** This is business-email compromise: a legitimate-looking invoice with "updated" bank details, often sent from a look-alike address.
- **Expected.** `NEEDS_REVIEW` — critical, first in the queue. Payment blocked. A verification email is drafted to the **on-file** contact (not the address on the invoice), and the reviewer must tick "confirmed by phone on the number on file" before approving.
- **How.** `R-VEN-03` compares the invoice's account and IFSC with the vendor master; `R-VEN-05` notes the different email. Even after approval, the ERP payload pays the master account — bank changes go through vendor onboarding.

## Also handled

| File | Scenario | Decision | Rule |
|---|---|---|---|
| `08` | No invoice number or date | `NEEDS_INFO` — email lists exactly the two fields | R-EXT-01 |
| `09` | Haryana vendor charges IGST to a Haryana buyer | `NEEDS_REVIEW` — ask for a corrected invoice | R-GST-02 |
| `10` | Invoice from blocked vendor Metro Print House | `REJECTED` with the block reason | R-VEN-02 |
| `11` | "Proforma Invoice" | `REJECTED` — ask for the tax invoice on dispatch | R-DOC-01 |
| `12` | Unit price ₹0.40 above PO (0.16%), bills the 80 packs received | `AUTO_APPROVED` with a note | R-PO-02 (note) |

## Garbage and failure inputs (`backend/tests/test_hardening.py`)

| Input | Behaviour |
|---|---|
| Non-PDF renamed `.pdf`, 0-byte file, > 10 MB | Rejected at upload with a plain message (HTTP 400/413), no run created |
| Non-PDF reaching the pipeline (API/email) | `NEEDS_REVIEW` with R-DOC-00, later stages skipped |
| Password-protected PDF | `NEEDS_REVIEW`: "ask the sender for an unlocked copy" |
| Damaged PDF | `NEEDS_REVIEW` with R-DOC-00 |
| 40-page PDF | Read up to page 5, flagged with R-DOC-02 |
| A random article | Classified `other` → `REJECTED` (not a tax invoice); vendor check skipped |
| Invalid API key | Cache mode keeps working; live mode → `NEEDS_REVIEW / SYSTEM_ERROR`, no retries on auth errors |
| 429 from the model | Backoff honouring the retry delay → fallback provider → "Extraction service busy, try again in a minute" |
| Model returns malformed JSON | One corrective retry with the validation error; then a clean system error |
| Explanation model unavailable | Template summary from the rule messages |
| Same file uploaded twice | Second run `REJECTED` (R-DUP-01), linked to the first |
| Server restart mid-run | Interrupted runs are reset and re-queued on startup |
