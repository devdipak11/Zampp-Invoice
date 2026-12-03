# Deploying Matchbook AP

This guide takes the project from its GitHub repository (https://github.com/devdipak11/Zampp-Invoice) to a public URL,
using only free services and no credit card. It takes about 20–30 minutes, most of it waiting for the first build.
You don't need to install anything on your computer: everything happens in the browser.

**What you end up with:** one web address (e.g. `https://matchbook-ap.onrender.com`) protected by a passcode.
It serves the web app and the API from one Docker container on **Render**, with run history in a **Neon**
Postgres database.

```
Browser ──► Render (Docker: FastAPI + built React app) ──► Neon Postgres
                         │
                         └──► Google Gemini API (reads new invoices)
```

---

## 0. What you need

| Account / tool | Why | Link |
|---|---|---|
| GitHub account | to fork the repository; Render deploys from your fork | https://github.com |
| Neon account | free Postgres database | https://neon.tech |
| Render account | free hosting (sign in with GitHub) | https://render.com |
| Google AI Studio | free Gemini API key | https://aistudio.google.com/apikey |

All four are free and none needs a card.

---

## 1. The repository

Render deploys from a GitHub repository your account owns.

- **If you own https://github.com/devdipak11/Zampp-Invoice**, there's nothing to do here — go to step 2.
- **Otherwise, fork it:** open the link above → **Fork** (top right) → keep the defaults → **Create fork**.
  You now have `https://github.com/<your-user>/Zampp-Invoice`; use it in every step below.

> The repository contains no secrets. API keys and the database password go into Render's dashboard (step 4) and
> are never committed.

---

## 2. Create the database (Neon)

1. Sign up at https://neon.tech and **create a project** (any name; pick the region closest to your users,
   e.g. *AWS Asia Pacific (Singapore)* for India).
2. On the project dashboard click **Connect** and copy the **connection string**. It looks like:

   ```
   postgresql://neondb_owner:AbC123xyz@ep-cool-name-123456.ap-southeast-1.aws.neon.tech/neondb?sslmode=require
   ```

   Copy only the URL starting with `postgresql://`, not a `psql '…'` command.
3. Keep it somewhere safe for step 4. You don't need to create any tables: the app creates them and loads its
   demo data on first start.

---

## 3. Get a Gemini API key and model ID

1. Go to https://aistudio.google.com/apikey and click **Create API key**. Copy it.
2. Find the exact ID of a current **Flash** (or Flash-Lite) model in AI Studio's model picker or model list,
   e.g. something like `gemini-…-flash`. **Copy it exactly**: model IDs change often and the app never guesses one.
   Pro models are generally not on the free tier.

> Without a key the app still works for the 12 built-in demo invoices (they're pre-read), but any **new upload**
> ends in "Needs review – system could not finish". Add the key to read new invoices.

---

## 4. Create the web service (Render)

1. Sign in to https://render.com with GitHub and allow Render to access the `Zampp-Invoice` repository.
2. Click **New → Blueprint**, choose the repository (`<your-user>/Zampp-Invoice`), and click **Connect**.
   If it isn't listed, click *Configure account* and give Render access to that repository.
   Render reads `render.yaml` and proposes one web service, **matchbook-ap** (Docker, free plan).
3. Fill in the variables Render asks for:

   | Variable | Value | Required |
   |---|---|---|
   | `DATABASE_URL` | the Neon connection string from step 2 | yes |
   | `APP_PASSCODE` | a passcode you choose; anyone using the site needs it | yes |
   | `GEMINI_API_KEY` | the key from step 3 | for new uploads |
   | `LLM_MODEL` | the exact Flash model ID from step 3 | for new uploads |

   The rest (`EXTRACTION_MODE`, `EXPLAIN_MODE`, `LLM_PROVIDER`, `UPLOADS_PER_HOUR`…) are pre-filled by
   `render.yaml`. Leave them as they are.
4. Click **Apply** / **Deploy Blueprint**.
5. Watch the deploy log. The first build takes about 5–10 minutes (it builds the frontend, then the Python image).
   It's done when the service shows **Live**, and the log contains `event=startup` and
   `event=seed message='empty database seeded with demo masters'`.
6. Your URL is shown at the top of the service page (`https://<service-name>.onrender.com`). If the name
   `matchbook-ap` was taken, Render adds a suffix.

---

## 5. Check that it works

Do this in a normal browser window and again in an **incognito** window.

1. Open the URL. You should see a passcode screen. Enter `APP_PASSCODE`.
2. Go to **Reference data** and click **Reset demo data** (top right).
3. Go to **Process invoice** and click **Run all**. The batch view should process 12 invoices in a few seconds.
4. Open the **Dashboard**. You should see **12 processed · 4 auto-approved · 4 in review · 1 needs info · 3 rejected**.
5. Open run #4. Under the decision it should say *"Expected: Needs review ✓"*. Every demo run shows a ✓ like this.
6. Upload one PDF invoice that is **not** one of the demo files (drag it onto **Process invoice**).
   Its run page should show the badge **Live model call**, and the fields should be filled in.
   If it ends in "Needs review – system error", see Troubleshooting below.
7. Check `https://<your-url>/api/health`. It should return `"status":"ok"` and `"database":"postgres"`.

---

## 6. Day-to-day notes

- **Cold starts.** A free Render service sleeps after ~15 minutes without traffic and takes 30–60 seconds to
  wake. The app shows a "starting up" screen and retries by itself. **Open the URL a minute before any demo.**
- **Uploaded files are temporary.** The free plan's disk is wiped on every restart or redeploy. Run history
  (decisions, reviews, PO balances) is safe in Neon, but older uploads' PDF previews will say "can't be
  previewed". The 12 demo PDFs are built into the image and are unaffected. **Reset demo data** before a demo
  keeps everything consistent.
- **Order matters for the demo.** Scenario 04 depends on 03, and 06 depends on 01. Always reset, then run in order
  (or use **Run all**).
- **Updating.** Every push to `main` redeploys automatically (`autoDeploy: true`). On a fork, click **Sync fork →
  Update branch** on GitHub to pull in changes from the original repository.
- **Changing a key or the passcode.** Render → service → **Environment** → edit → **Save, rebuild and deploy**.
- **Free-tier limits.** Gemini's free tier allows only a few requests per minute. The app retries and backs off
  on its own; the demo files never use the API. Upload limit: 20 files per hour per visitor (`UPLOADS_PER_HOUR`).
- **Data note.** On Gemini's free tier Google may use prompts to improve its products. The demo invoices are
  synthetic, so that's fine; don't upload real confidential invoices to a free-tier deployment.

---

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Build fails at `npm ci` | fork is out of date or `package-lock.json` was edited | **Sync fork** on GitHub, then Render → **Manual Deploy → Deploy latest commit** |
| Blueprint can't find the repository | Render has no access to it | Render → Account settings → GitHub → *Configure*, add the `Zampp-Invoice` repository |
| Deploy log: `could not translate host name` / `connection refused` | wrong `DATABASE_URL` | Paste the Neon URL again (starts with `postgresql://`, ends with `?sslmode=require`) |
| Deploy log: `password authentication failed` | Neon password was reset | Copy a fresh connection string from Neon → Connect |
| Site says "Passcode required" for the right passcode | trailing space in `APP_PASSCODE` | Edit the variable in Render, redeploy |
| Site shows "service is starting up" for minutes | first boot or a crash loop | Check Render → **Logs**; a crash usually means a bad `DATABASE_URL` |
| New upload → "language-model API key was rejected" | wrong `GEMINI_API_KEY` | Create a new key in AI Studio, update it in Render |
| New upload → "The model '…' was not found" | wrong or retired `LLM_MODEL` | Copy the exact current Flash model ID from AI Studio |
| New upload → "has no free-tier quota on this API key" | that model isn't on the free tier (Google reports a limit of 0) | In AI Studio pick a **Flash-Lite** or another Flash model, put its ID in `LLM_MODEL` |
| Need to see the real model error | — | **How it works → Reading service health → Last model error**, or Render → Logs, search `event=llm_error` |
| New upload → "Extraction service busy, try again in a minute (…)" | free-tier rate limit or Google overloaded (the reason is in brackets) | Wait a minute, open the run and click **Run again** |
| Demo runs show "got … (scenarios are order-dependent)" | ran out of order, or ran twice | **Reset demo data**, then **Run all** |
| `/api/health` says `"database":"sqlite"` | `DATABASE_URL` not set | Add it in Render → Environment and redeploy |

---

## Optional: try it locally first

Needs Git, Python 3.11+ and Node 20+.

```bash
git clone https://github.com/<your-user>/Zampp-Invoice.git && cd Zampp-Invoice
python -m venv .venv
# macOS/Linux:  .venv/bin/pip install -r backend/requirements-dev.txt
# Windows:      .venv\Scripts\pip install -r backend\requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..
cp .env.example .env            # optionally add GEMINI_API_KEY and LLM_MODEL
cd backend
../.venv/bin/python -m uvicorn app.main:app --port 8000     # Windows: ..\.venv\Scripts\python.exe -m uvicorn ...
```

Open http://localhost:8000. Locally it uses a SQLite file, so no database setup is needed.

With Docker installed you can test the exact production image:

```bash
docker build -t matchbook-ap .
docker run -p 8000:8000 -e APP_PASSCODE=test matchbook-ap
```

## Other hosts

Railway, Fly.io or any service that runs a Dockerfile works the same way. Point it at the repo's `Dockerfile`,
set the same environment variables, use health check path `/api/health`, and make sure it routes traffic to the
`PORT` environment variable (the container listens on `$PORT`, default 8000).
