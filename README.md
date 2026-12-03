# Matchbook AP

**Vendor invoices, from PDF to decision.** Matchbook AP takes a vendor invoice PDF (digital or a phone scan),
reads it with a language model, checks it against the vendor master, purchase orders and goods receipts, and
lands it in one of four outcomes — with plain-English reasoning and the evidence behind every check.

| Decision | Meaning | What happens automatically |
|---|---|---|
| **Auto-approved** | Everything matches within policy | ERP posting payload drafted, PO balance consumed |
| **Needs review** | A person must judge something specific | Review queue card with *the exact question* and a suggested action |
| **Needs info** | Only the vendor can fix it | Email drafted to the vendor's **on-file** contact listing what's missing |
| **Rejected** | Must not be paid | Reason recorded, link to the original if it's a duplicate, notice drafted |

> **The model reads, rules decide, the model explains.** The language model is used only to read messy
> documents and to write the summary. Every approve / hold / reject comes from deterministic, versioned,
> unit-tested rules (`backend/app/rules`, `backend/app/pipeline/decide.py`) with thresholds in
> `backend/app/policy.yaml`. The model never sees the decision logic and cannot override it.

## Architecture in 30 seconds

```
React (Vite, TS, Tailwind)  ──HTTP/SSE──►  FastAPI  ──►  9-stage pipeline (one worker thread per run)
  dashboard · live run view                 │              Receive → Read → Extract (LLM) → Validate → Vendor
  review queue · policy what-if             │              → Duplicates → PO/GRN match → Decide → Explain & act
                                            ├─ SQLModel: SQLite locally, Postgres (Neon) in production
                                            ├─ LLM layer: Gemini (free tier), retries/backoff, clear errors
                                            └─ extraction cache: demo files never depend on API quota
```

- Each stage writes a step record and streams `step_started / step_completed / run_completed` over Server-Sent
  Events; refreshing mid-run rehydrates from the database.
- A stage error never crashes a run: it becomes `NEEDS_REVIEW` with rule `R-SYS-01`.
- Money is `Decimal` end to end (stored as exact strings); every amount on screen is ₹ with Indian grouping.

Docs: [process map](docs/PROCESS_MAP.md) · [rules](docs/RULES.md) · [edge cases](docs/EDGE_CASES.md) ·
[assumptions](docs/ASSUMPTIONS.md) · [demo script](docs/DEMO_SCRIPT.md) · [interview prep](docs/INTERVIEW_PREP.md)

## Run it locally (about 5 minutes)

Prerequisites: Python 3.11+ (3.12 in Docker), Node 20+.

```bash
# 1. install
python -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt        # Windows: .venv\Scripts\pip ...
cd frontend && npm ci && cd ..

# 2. configure (optional — without a key the 12 demo invoices still run from the cache)
cp .env.example .env      # add GEMINI_API_KEY and LLM_MODEL (exact Flash model ID from Google AI Studio)

# 3. run: API on :8000 + UI on :5173
make dev                  # Windows: .\make.ps1 dev
```

Open http://localhost:5173. Or build once and let FastAPI serve everything from one port:

```bash
make build && cd backend && ../.venv/bin/python -m uvicorn app.main:app --port 8000   # http://localhost:8000
```

| Task | make | Windows |
|---|---|---|
| All tests (pytest: unit + golden + API + hardening; Playwright smoke) | `make test` | `.\make.ps1 test` |
| Reset demo data | `make seed` or the button on *Reference data* | `.\make.ps1 seed` |
| Regenerate seed data, the 12 PDFs, scans and manifest | `make data` | `.\make.ps1 data` |
| Re-read the demo PDFs with the live model into the committed cache | `make cache` | `.\make.ps1 cache` |

Tests never call a live API: they run in cache mode and mock the model for the failure paths.

## Run the demo

1. *Reference data* → **Reset demo data** (scenarios are order-dependent: 04 needs 03, 06 needs 01).
2. *Process invoice* → run scenarios in order, or **Run all** to watch the batch view.
3. Headline cases: **01/02** happy paths · **03→04** split billing over-runs the PO · **05** phone scan with no
   PO → suggested PO · **06** resent re-scan caught as a duplicate · **07** changed bank details held as critical.
4. *Review queue* → approve the PO balance only on 04, confirm the suggested PO on 05.
5. *Policy* → change a threshold and preview how past invoices would have been decided.

The full script with talking points is in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

### About the "cached extraction" badge
Demo PDFs are pre-read and stored in `data/llm_cache/` so the demo works even when a free-tier API is slow or out
of quota. Every **new upload is read live**. Until `make cache` has been run with an API key, the committed cache
holds the generator's ground truth for the demo files and the run view labels it *cached reference extraction*;
`make cache` replaces it with the model's own readings.

## Deploy (Render + Neon, free tiers)

Step-by-step guide with checks and troubleshooting: **[DEPLOYMENT.md](DEPLOYMENT.md)**. In short:


1. Create a Neon Postgres database; copy its connection string.
2. On Render, *New → Blueprint* from this repo (`render.yaml`, one Docker web service, health check `/api/health`).
3. Set `DATABASE_URL`, `APP_PASSCODE`, `GEMINI_API_KEY`, `LLM_MODEL`.
4. The database is seeded on first boot. Share the URL **and** the passcode.

A free Render instance sleeps when idle and takes ~30–60 s to wake: open the URL a minute before a demo or
recording. The UI shows a "starting up" screen and retries on its own.

## Configuration

See `.env.example`. Key switches: `EXTRACTION_MODE` (`cache_then_live` default, `cache`, `live`),
`EXPLAIN_MODE` (`llm_then_template` default, `template`, `llm`),
`APP_PASSCODE`, `UPLOADS_PER_HOUR`. Optional email intake: `IMAP_HOST/USER/PASSWORD` (polls a dedicated
inbox) or `POST /api/intake/email` (inbound-email webhook).

## API

```
POST /api/runs                     multipart files → queued runs        GET  /api/runs?decision=&vendor=&q=&page=
POST /api/runs/demo/{scenario}     run a committed demo file            GET  /api/runs/{id}   (steps, rules, drafts…)
GET  /api/runs/{id}/events         SSE (replays steps, then live)       GET  /api/runs/{id}/file
POST /api/runs/{id}/review         approve | confirm_po | reject | request_info (+ note, partial amount)
GET  /api/review-queue             GET /api/stats      GET /api/masters/{vendors|pos|grns}      GET /api/rules
GET/PUT /api/policy                POST /api/policy/simulate (what-if)  POST /api/demo/reset    GET /api/health
```

## Repository

```
backend/app        FastAPI app, pipeline stages, rules, LLM provider layer, policy.yaml
backend/tests      unit (every rule, boundaries), golden (all 12 scenarios), API, hardening
data/seed          vendors, POs, GRNs, buyer (generated: data/generators/make_seed.py)
data/invoices      the 12 demo PDFs + MANIFEST.json (make_invoices.py, make_scans.py)
data/llm_cache     cached extractions keyed by file SHA-256
frontend           React app; e2e/ holds the Playwright smoke test
docs               process map, rules, edge cases, assumptions, demo script, interview prep
```

All companies, people, GSTINs, bank accounts and email addresses in the demo data are fictional
(email domains use the reserved `.example` TLD).
