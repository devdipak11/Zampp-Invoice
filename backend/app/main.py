"""FastAPI app: API routers, passcode gate, request logging, and the built frontend served from /."""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import email_intake, worker
from .config import FRONTEND_DIST, get_settings
from .routers import demo, masters, review, runs, stats
from .seed import seed_if_empty

logging.basicConfig(level=logging.INFO, format="%(asctime)s level=%(levelname)s logger=%(name)s %(message)s")
log = logging.getLogger("matchbook")


@asynccontextmanager
async def lifespan(app: FastAPI):
    seeded = seed_if_empty()
    if seeded:
        log.info("event=seed message='empty database seeded with demo masters'")
    demo.load_policy_override()
    await worker.start()
    poller = asyncio.create_task(email_intake.poller())
    s = get_settings()
    log.info("event=startup extraction_mode=%s explain_mode=%s provider=%s model_set=%s passcode=%s",
             s.extraction_mode, s.explain_mode, s.llm_provider, bool(s.llm_model), bool(s.app_passcode))
    yield
    poller.cancel()
    await worker.stop()


app = FastAPI(title="Matchbook AP", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

OPEN_PATHS = {"/api/health"}


@app.middleware("http")
async def gate_and_log(request: Request, call_next):
    started = time.perf_counter()
    path = request.url.path
    s = get_settings()
    if path.startswith("/api/") and path not in OPEN_PATHS and s.app_passcode and request.method != "OPTIONS":
        given = request.headers.get("x-passcode") or request.query_params.get("passcode") or ""
        if not secrets.compare_digest(given.encode(), s.app_passcode.encode()):
            return JSONResponse({"detail": "Passcode required"}, status_code=401)
    try:
        response = await call_next(request)
    except Exception:
        log.exception("event=unhandled path=%s", path)
        return JSONResponse({"detail": "Something went wrong on our side. The error has been logged."},
                            status_code=500)
    if path.startswith("/api/") and not path.endswith("/events"):
        log.info("event=request method=%s path=%s status=%s ms=%d", request.method, path, response.status_code,
                 (time.perf_counter() - started) * 1000)
    return response


@app.get("/api/auth/check")
def auth_check():
    return {"ok": True}


for r in (runs.router, review.router, stats.router, masters.router, demo.router, email_intake.router):
    app.include_router(r)

# ------------------------------------------------------------------------------------------- frontend
if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path.startswith("api/"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    candidate = FRONTEND_DIST / full_path
    if full_path and candidate.is_file() and FRONTEND_DIST in candidate.resolve().parents:
        return FileResponse(candidate)
    index = FRONTEND_DIST / "index.html"
    if index.exists():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Frontend not built. Run `npm run build` in frontend/ or use the Vite dev "
                                   "server on :5173."}, status_code=404)
