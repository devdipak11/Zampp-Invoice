"""Email intake (stretch goal): invoices arrive as PDF attachments.

Two ways in, both creating runs with source=email:
  * IMAP polling of a dedicated inbox (IMAP_HOST / IMAP_USER / IMAP_PASSWORD), every IMAP_POLL_SECONDS.
  * POST /api/intake/email — an inbound-email webhook (multipart: sender, subject, attachments).
Non-PDF attachments are ignored. Only unseen messages are read; they are marked seen after processing.
"""
from __future__ import annotations

import asyncio
import email
import imaplib
import logging
from email.message import Message

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlmodel import Session

from . import worker
from .config import get_settings
from .db import get_session, session_scope
from .pipeline.intake import check_upload
from .pipeline.runner import create_run

log = logging.getLogger("matchbook.email")
router = APIRouter(prefix="/api")
_status = {"enabled": False, "last_poll": None, "last_error": None, "processed": 0}


def pdf_attachments(msg: Message) -> list[tuple[str, bytes]]:
    out = []
    for part in msg.walk():
        name = part.get_filename() or ""
        ctype = part.get_content_type()
        if part.get_content_maintype() == "multipart":
            continue
        if ctype == "application/pdf" or name.lower().endswith(".pdf"):
            data = part.get_payload(decode=True) or b""
            if data:
                out.append((name or "attachment.pdf", data))
    return out


def poll_once() -> list[int]:
    s = get_settings()
    ids: list[int] = []
    conn = imaplib.IMAP4_SSL(s.imap_host)
    try:
        conn.login(s.imap_user, s.imap_password)
        conn.select(s.imap_folder)
        typ, data = conn.search(None, "UNSEEN")
        for num in (data[0].split() if data and data[0] else []):
            typ, msg_data = conn.fetch(num, "(RFC822)")
            if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            with session_scope() as session:
                for name, blob in pdf_attachments(msg):
                    if check_upload(blob, s.max_upload_mb):
                        continue
                    run = create_run(session, blob, name, source="email")
                    ids.append(run.id)
            conn.store(num, "+FLAGS", "\\Seen")
    finally:
        try:
            conn.logout()
        except Exception:
            pass
    return ids


async def poller() -> None:
    s = get_settings()
    if not (s.imap_host and s.imap_user and s.imap_password):
        return
    _status["enabled"] = True
    from .models import utcnow
    from .timeutil import iso

    while True:
        try:
            ids = await asyncio.to_thread(poll_once)
            for rid in ids:
                await worker.enqueue(rid)
            _status["processed"] += len(ids)
            _status["last_error"] = None
        except Exception as exc:  # keep polling
            log.warning("IMAP poll failed: %s", exc)
            _status["last_error"] = str(exc)[:200]
        _status["last_poll"] = iso(utcnow())
        await asyncio.sleep(max(15, s.imap_poll_seconds))


@router.get("/intake/email/status")
def email_status():
    return _status


@router.post("/intake/email")
async def inbound_email(sender: str = Form(""), subject: str = Form(""), attachments: list[UploadFile] = File(...),
                        session: Session = Depends(get_session)):
    created = []
    max_mb = get_settings().max_upload_mb
    for f in attachments:
        data = await f.read()
        if check_upload(data, max_mb):
            continue
        run = create_run(session, data, f.filename or "attachment.pdf", source="email")
        created.append({"run_id": run.id, "file_name": run.file_name})
    if not created:
        raise HTTPException(400, "No PDF attachments in this email.")
    for c in created:
        await worker.enqueue(c["run_id"])
    log.info("email intake from=%s subject=%s runs=%s", sender, subject, [c["run_id"] for c in created])
    return {"runs": created}
