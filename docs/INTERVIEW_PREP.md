# Interview prep

Crisp answers, drawn from what the build actually does. Edit into your own words.

**1. Why PS-1? Why this stack?**
Invoice processing is the core of AP automation, the inputs can be fully generated (so the live demo has no
dependency on scraping the web), and the decision logic is rich enough to show judgment: matching, tolerances,
duplicates, fraud. Python because the PDF tooling is best there (PyMuPDF), FastAPI for async + Server-Sent Events,
React for a responsive live view, Postgres for durable history, Gemini's free tier because it reads PDFs and scans
natively in one call — total running cost ₹0.

**2. Why not let the model decide? What happens when extraction is wrong?**
Decisions must be reproducible and auditable; a model can be confidently wrong and can't explain its own policy.
So the model only reads. Misreads are caught three ways: every field carries a confidence (critical fields below
80% go to review, highlighted), every value carries the verbatim text it was read from, and the arithmetic
cross-checks — a misread total fails "lines + tax = total", a misread GSTIN fails its check digit.

**3. How did you pick the tolerances? What would you change for a real client?**
Typical AP defaults: unit price within 2% or ₹500 (whichever is lower — so expensive items can't creep by a large
absolute amount), ₹1 rounding, 1% PO over-billing, ₹5 lakh auto-approval ceiling. All live in `policy.yaml`,
are editable on the Policy page, and every run records the policy version. For a client: per-vendor and
per-category tolerances, learned from historical approvals, and the what-if preview to show the impact before
changing them.

**4. Why is an inferred PO not auto-approved?**
Control design. PO-less spend is a classic leakage point; the system's suggestion is good (amount, description
and date scoring, with a minimum lead over the runner-up), but confirming takes one click and keeps a human
accountable. It's a policy switch if a client wants otherwise.

**5. How does duplicate detection avoid false positives?**
Several signals must agree for a rejection: same vendor, same amount within ₹1, within 30 days, and invoice
numbers at least 85% similar. If the vendor, amount and window agree but the number doesn't, it's a *possible*
duplicate and goes to a person — a repeat order is never rejected automatically. Exact file hash and exact
vendor + number are also caught. Runs that failed on a system error don't block a retry.

**6. What does it cost per invoice and how fast is it?**
One model call per invoice (extraction and classification together); explanations are cached. Token counts are
logged for every live call and the About page shows the average per invoice, plus a paid-tier cost estimate once
prices are set in the environment. On the free tier the cost is ₹0. Processing from a cached reading takes tens
of milliseconds; a live call is typically a few seconds and dominates the time. A real client needs a paid tier:
higher limits, and invoice data that isn't used for training.

**7. How would this scale to 10,000 invoices a month?**
That's ~15 an hour on average — the architecture already queues runs. To scale: multiple queue workers (with
per-vendor ordering so duplicate checks stay correct), a vendor-template cache to skip the model for known
layouts, the batch API for overnight volumes, and review-queue SLAs with assignment. Postgres handles the volume
easily.

**8. What's the "cached extraction" badge?**
Demo reliability. Demo files were read once and stored, so a live demo can't be derailed by a free-tier rate
limit. It's labelled on every run. New uploads always run live — happy to run one of yours now.

**9. What would you build next, and what did you deliberately leave out?**
Next: real email intake into a shared inbox (the IMAP poller and webhook exist), learning vendor-specific layouts
and tolerances, posting to the ERP, and assignment/SLAs in the review queue. Left out on purpose: credit notes
(different flow), multi-currency and multi-entity, and automatic sending of emails — a person sends them.

**10. One sentence for a CFO?**
It reads every vendor invoice, pays the ones that match what you ordered and received, and stops — with the exact
reason — the duplicates, over-billing and bank-detail fraud that people miss on a busy day.

## Likely follow-ups
- *Can the model be prompt-injected by text on an invoice?* It can only change what it extracts; it never sees or
  controls the rules. Injected text would at worst produce wrong values, which the cross-checks then catch.
- *What if a vendor really changed banks?* The reviewer confirms by phone on the number on file, and the change
  goes through vendor onboarding; AP still pays the master account until then.
- *How do you know the rules are right?* 123 backend tests: every rule at its boundaries (exactly at tolerance,
  ₹1 over), all 12 scenarios end to end, the API, and every failure path with a mocked model — plus a browser test.
