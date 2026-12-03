# Assumptions

One line each, with the reason.

## Business context
- Indian GST context — the problem is set in Indian AP, and GST checks (tax head, GSTIN checksum) add real-world rigour.
- INR only — every demo vendor is domestic; multi-currency would need FX rates and is out of scope.
- One buying entity (Acme Foods Pvt Ltd, Haryana, state 06) — keeps intra/inter-state GST logic unambiguous.
- Credit notes, proformas, quotations and statements are out of scope and rejected with a note — only a tax invoice creates a payable.
- A PO is required by policy (`approval.require_po`) — PO-less spend is a classic leakage point.
- An inferred PO is never auto-approved by default (`auto_approve_inferred_po: false`) — a one-click human confirmation is cheap insurance.
- Goods are matched three-way (PO + GRN), services two-way (PO only) — services have no goods receipt.
- The GRN table stands in for a receiving system — in production this comes from the ERP / WMS.
- Email intake is simulated by upload; an IMAP poller and an inbound webhook exist but are optional — keeps the demo self-contained.
- Tolerances are typical AP defaults (2% / ₹500 price, ₹1 rounding, 1% PO over-billing, ₹5,00,000 auto-approval ceiling) and editable on the Policy page — real clients tune them per vendor/category.
- Differences above ₹1 and up to ₹5 are approved with a note (`rounding_note_inr`) — the brief treats a ₹3 rounding gap as a warning, not a hold.
- Billing below the PO price is a note, never a hold — paying less than agreed is not a control failure.
- Vendor emails are drafted, never sent automatically, and always go to the master contact — an attacker can print any address on an invoice.
- Payment always goes to the bank account in the vendor master, even after a human approves a bank-change invoice — the master must be updated through vendor onboarding, not through AP.

## Matching and duplicates
- The invoice-number key only removes separators and case (leading zeros kept) — near-identical numbers are left to the fuzzy rule so its reasoning is visible (`SGP/26-27/0142` vs `SGP-26-27-142` → 95% similar).
- A confirmed duplicate needs every signal to agree (same vendor, total within ₹1, within 30 days, number ≥ 85% similar); same vendor + amount + window alone is only a *possible* duplicate, held for a human — avoids false rejections of repeat orders.
- Runs that ended in a system error don't count as "already processed" — so re-running the same file after an outage is not rejected as a duplicate.
- Cumulative billing compares invoice totals including GST against the PO total including GST — that's the cash that leaves.
- PO consumption is written only on approval (auto or human), and a human can approve a partial amount — so a rejected or held invoice never eats the PO balance.
- Quantity is checked per invoice against received quantity; over-billing across invoices is caught by value (R-PO-04) — tracking billed quantity per PO line was not needed for the scenarios.
- A bundled single line ("stationery as per order") is matched against the PO's taxable value instead of line by line — the prompt forbids inventing a breakdown.
- PO inference scores amount closeness to the PO *balance* (0.5), description similarity (0.3) and PO-before-invoice (0.2); it suggests only with score ≥ 0.75 and a 0.15 lead — otherwise candidates are listed for the human.

## Model and data
- Gemini (free tier, a Flash model) is the reader; the model ID is read from `LLM_MODEL` and never hard-coded — model IDs change often. A Groq provider exists in code (page images + text layer) but is not used in this deployment.
- A 429 with a quota limit of 0, an unknown model ID, or a text-only model fails immediately with a specific message instead of retrying — retries can't fix configuration.
- On free tiers the provider's data-use terms apply (on Gemini's free tier Google may use prompts to improve its products). Acceptable here because all invoices are synthetic; a real client needs a paid tier or a private deployment so invoice data isn't used for training.
- One extraction call per invoice (fields + classification together) — free-tier request limits are low.
- Retries: up to 3 tries per provider with exponential backoff honouring the API's retry delay, within ~40 s, then the fallback provider, then `NEEDS_REVIEW / SYSTEM_ERROR` ("Extraction service busy, try again in a minute").
- Demo files are pre-read into `data/llm_cache`; until `make cache` runs with a key, those entries are the generator's ground truth, labelled "reference" in the UI — the demo must not depend on API quota, and the label keeps it honest.
- Confidence in a reference extraction is 1.0 by construction — it is ground truth, not a model guess.
- Explanations are cached by prompt hash — identical decisions don't spend quota twice.
- Vendor email bodies are templates, not model text — deterministic, nothing invented in a message to a supplier.
- Documents longer than 5 pages are read up to page 5 (`extraction.max_pages`) and flagged — invoices rarely run longer, and it bounds cost.
- Runs execute one at a time (`WORKER_CONCURRENCY=1`) — stays under per-minute model limits and keeps duplicate detection strictly ordered.
- "Today" for date checks can be pinned with `AS_OF_DATE` — the demo invoices are dated November 2026 and tests must be deterministic.

## Platform
- Python 3.11 locally, 3.12 in the Docker image — both supported; nothing version-specific is used.
- The access gate is a shared passcode, plus 20 uploads/hour per IP — enough to stop strangers burning API credit; not a user system.
- Demo reset restarts run numbering at #1 (SQLite naturally, Postgres via `TRUNCATE … RESTART IDENTITY`) — messages such as "duplicate of run #1" match the demo script.
- All demo companies, people, GSTINs, bank accounts and emails are fictional; GSTINs carry valid check digits and email domains use `.example`.
