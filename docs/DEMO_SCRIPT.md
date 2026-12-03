# Demo script

## Before recording or presenting
1. Open the production URL a minute early to wake the instance (free tier sleeps; cold start 30–60 s).
2. *Reference data* → **Reset demo data**. Run numbers restart at #1.
3. Open the dashboard (empty). Close other tabs; turn off notifications.
4. Check *How it works → Reading service health* before any live upload: calls today, 429s in the last hour.
5. Keep a never-seen invoice PDF ready for the "upload one of yours" moment.

## 5-minute video

| Time | Show | Say (gist) |
|---|---|---|
| 0:00–0:30 | Dashboard (empty) | An AP clerk processes hundreds of PDF invoices a month — clean ones and phone scans. The expensive mistakes are duplicates, over-billing and payment fraud, usually on a Friday afternoon. |
| 0:30–1:00 | *How it works* → process map | Nine stages. **The model reads, rules decide, the model explains.** The model only reads the document and writes the summary; every decision comes from fixed, tested rules, so the same invoice always gets the same answer and every decision is auditable. |
| 1:00–2:00 | *Process invoice* → run **01** | Narrate the stages as they light up. Open *Extracted fields*: each value has a confidence and the exact text it came from — click the crosshair to see it on the page. *PO match*: three lines against PO-4501 and GRN-7801 — a three-way match. Decision: auto-approved; open the ERP payload — it pays the bank account in the vendor master. |
| 2:00–2:50 | Run **07** | Everything matches — PO, receipt, prices — yet it's held as **critical**. The bank account differs from the master, and the invoice asks us to "update" it. That's business-email compromise. The verification email goes to the contact on file, not the address printed on the invoice — fraudsters control that one. Approval requires confirming by phone. |
| 2:50–3:50 | Run **03**, then **04** | 03 is approved and consumes 60% of PO-4520 (show the balance bar). 04 looks fine alone, but together they bill 115%. The review question gives the exact numbers. *Review queue* → **Approve ₹1,70,240 only** with a note → the run shows machine decision vs human decision, and the PO is exactly 100% consumed. |
| 3:50–4:30 | Run **06** | A re-scan of invoice 01 with the number typed differently. The file fingerprint is different and the number doesn't match exactly — but same vendor, same amount, same date, 95% similar number: rejected, linked to run #1. If only some signals agree, it's held for a person, not rejected. |
| 4:30–5:00 | Dashboard (populated) | KPIs and why invoices were held. Limitations and next: real email intake, learning vendor-specific layouts, posting to the ERP. |

## Live interview demo (same order, plus)
- **05** — phone scan, no PO: the system suggests PO-4533 with its score and reasons; confirm with one click in the queue.
- **08–12** on request: missing number/date → vendor email; wrong GST type; blocked vendor; proforma; small price variance approved with a note.
- **Policy what-if**: raise "PO over-billing allowance" to 20% → *Preview impact* → invoice 04 would have been auto-approved. Restore defaults.
- **Fresh upload**: upload an unseen invoice (theirs, ideally). It runs live — the badge says *Live model call*.
- **Run all**: from *Process invoice* to show the batch view draining the queue.

Rehearse the full sequence at least three times on the production URL, with a reset between rehearsals.

## If something goes wrong live
- Model rate-limited → demo files still run from the cache; the uploaded file shows "Extraction service busy" and *Run again* retries it.
- Scenario decided differently than expected → the run page shows "Expected: …"; scenarios are order-dependent, so reset and run in order.
- Instance asleep → the UI shows a starting-up screen and retries automatically.
