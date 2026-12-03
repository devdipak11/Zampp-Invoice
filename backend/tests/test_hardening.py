"""Phase 5 hardening: garbage inputs, LLM failure paths (mocked — no live calls), passcode gate, rate limit."""
import json
from decimal import Decimal

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.config import INVOICE_DIR
from app.llm import router as llm_router
from app.llm.providers import LLMError, LLMProvider, LLMResult
from app.main import app
from app.pipeline.explain import template_summary
from app.pipeline.decide import decide
from app.pipeline.types import RunContext, fail

from .conftest import MANIFEST, run_bytes

GOOD_EXTRACTION = json.loads(
    next((INVOICE_DIR.parent / "llm_cache").glob("*.json")).read_text(encoding="utf-8"))["extraction"]


class FakeProvider(LLMProvider):
    """Scripted provider: each call pops the next behaviour (an LLMError to raise, or a dict/str to return)."""

    def __init__(self, name: str, script: list):
        self.name = name
        self.script = list(script)
        self.calls = 0

    @property
    def model(self):
        return f"{self.name}-test-model"

    def configured(self):
        return True

    def _next(self):
        self.calls += 1
        item = self.script.pop(0) if self.script else self.script_default
        if isinstance(item, Exception):
            raise item
        text = item if isinstance(item, str) else json.dumps(item)
        return LLMResult(provider=self.name, model=self.model, text=text, tokens_in=1200, tokens_out=400)

    script_default = LLMError("server", "no more script")

    def extract(self, pdf_bytes, page_images, schema, correction=None):
        return self._next()

    def explain(self, prompt):
        return self._next()


def pdf_with_text(text: str, pages: int = 1) -> bytes:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"{text} (page {i + 1})", fontsize=11)
    return doc.tobytes()


@pytest.fixture
def live(settings, fresh):
    settings.extraction_mode = "live"
    sleeps = []
    yield settings, sleeps


def use(providers: dict, sleeps: list):
    llm_router.set_test_providers(providers, sleep=lambda s: sleeps.append(s))


# ----------------------------------------------------------------------------------------------- garbage inputs
def test_upload_rejects_non_pdf_and_empty_cleanly(fresh):
    with TestClient(app) as c:
        r = c.post("/api/runs", files=[("files", ("fake.pdf", b"PK\x03\x04 this is a zip", "application/pdf"))])
        assert r.status_code == 400 and "not a PDF" in r.json()["detail"]["message"]
        r = c.post("/api/runs", files=[("files", ("empty.pdf", b"", "application/pdf"))])
        assert r.status_code == 400 and "empty" in r.json()["detail"]["message"]
        # one good + one bad: the good one runs, the bad one is reported
        good = (INVOICE_DIR / MANIFEST[0]["file"]).read_bytes()
        r = c.post("/api/runs", files=[("files", ("a.pdf", good, "application/pdf")),
                                       ("files", ("b.pdf", b"nope", "application/pdf"))])
        assert r.status_code == 200 and len(r.json()["runs"]) == 1 and len(r.json()["rejected"]) == 1


def test_non_pdf_reaching_pipeline_is_held_not_crashed(fresh):
    res = run_bytes(b"GIF89a not a pdf", "renamed.pdf")
    assert res["run"].status == "completed"
    assert res["run"].decision == "NEEDS_REVIEW" and res["run"].reason_codes == ["R-DOC-00"]


def test_encrypted_pdf(fresh):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Invoice")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    res = run_bytes(data, "locked.pdf")
    assert res["run"].decision == "NEEDS_REVIEW"
    assert "password" in res["rules"]["R-DOC-00"].message


def test_damaged_pdf(fresh):
    res = run_bytes(b"%PDF-1.7\n garbage garbage", "broken.pdf")
    assert res["run"].decision == "NEEDS_REVIEW" and "R-DOC-00" in res["run"].reason_codes


def test_forty_page_pdf_is_capped(live):
    settings, sleeps = live
    use({"gemini": FakeProvider("gemini", [GOOD_EXTRACTION])}, sleeps)
    res = run_bytes(pdf_with_text("Annual report", pages=40), "long.pdf")
    assert res["rules"]["R-DOC-02"].outcome == "warn"
    assert res["rules"]["R-DOC-02"].evidence == {"pages": 40, "pages_read": 5}
    assert res["run"].status == "completed"


def test_random_article_is_rejected_as_not_an_invoice(live):
    settings, sleeps = live
    article = {"document_type": "other", "vendor": {"name": ""}, "invoice_number": "", "invoice_date": "",
               "po_reference": "", "line_items": [], "total": None, "field_meta": []}
    use({"gemini": FakeProvider("gemini", [article])}, sleeps)
    res = run_bytes(pdf_with_text("The long history of the monsoon in South Asia"), "article.pdf")
    assert res["run"].decision == "REJECTED" and res["run"].reason_codes == ["R-DOC-01"]


# ----------------------------------------------------------------------------------------------- LLM failures
def test_cache_mode_works_without_any_key(fresh, settings):
    settings.gemini_api_key = "definitely-invalid"
    settings.llm_model = "some-model"
    item = MANIFEST[0]
    res = run_bytes((INVOICE_DIR / item["file"]).read_bytes(), item["file"])
    assert res["run"].decision == "AUTO_APPROVED"


def test_invalid_key_fails_gracefully_in_live_mode(live):
    settings, sleeps = live
    use({"gemini": FakeProvider("gemini", [LLMError("auth", "API key not valid")])}, sleeps)
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    assert res["run"].decision == "NEEDS_REVIEW" and res["run"].reason_codes == ["R-SYS-01"]
    assert "API key" in res["rules"]["R-SYS-01"].message
    assert sleeps == []  # auth errors are not retried


def test_429_backoff_then_success(live):
    settings, sleeps = live
    gem = FakeProvider("gemini", [LLMError("rate_limited", "quota", retry_after=7), GOOD_EXTRACTION])
    use({"gemini": gem}, sleeps)
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    assert gem.calls == 2 and sleeps == [7]  # honoured the API's retry delay
    assert res["run"].extraction_source == "live"


def test_429_exhausted_then_groq_fallback(live):
    settings, sleeps = live
    settings.llm_fallback = "groq"
    gem = FakeProvider("gemini", [LLMError("rate_limited", "q")] * 3)
    groq = FakeProvider("groq", [GOOD_EXTRACTION])
    use({"gemini": gem, "groq": groq}, sleeps)
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    assert gem.calls == 3 and groq.calls == 1
    assert sleeps == [2.0, 4.0]  # exponential backoff between the three tries
    assert res["run"].llm_provider == "groq"


def test_everything_busy_becomes_system_error(live):
    settings, sleeps = live
    settings.llm_fallback = "groq"
    use({"gemini": FakeProvider("gemini", [LLMError("rate_limited", "q")] * 3),
         "groq": FakeProvider("groq", [LLMError("server", "503")] * 3)}, sleeps)
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    assert res["run"].decision == "NEEDS_REVIEW" and res["run"].reason_codes == ["R-SYS-01"]
    assert "Extraction service busy, try again in a minute" in res["rules"]["R-SYS-01"].message
    assert "busy" in res["run"].review_question.lower() or "re-run" in res["run"].suggested_action.lower()


def test_retry_budget_is_respected(live):
    settings, sleeps = live
    use({"gemini": FakeProvider("gemini", [LLMError("rate_limited", "q", retry_after=55)] * 3)}, sleeps)
    run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    assert sleeps == []  # a 55 s retry delay exceeds the ~40 s budget: fail over immediately


def test_schema_failure_retries_once_with_the_error(live):
    settings, sleeps = live
    gem = FakeProvider("gemini", ["{not json", GOOD_EXTRACTION])
    use({"gemini": gem}, sleeps)
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    assert gem.calls == 2 and res["run"].extraction_source == "live"


def test_schema_failure_twice_is_graceful(live):
    settings, sleeps = live
    use({"gemini": FakeProvider("gemini", ["{bad", "[1, 2, 3]"])}, sleeps)
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    assert res["run"].reason_codes == ["R-SYS-01"]


def test_explanation_falls_back_to_template(fresh, settings):
    settings.explain_mode = "llm_then_template"
    use({"gemini": FakeProvider("gemini", [LLMError("rate_limited", "q")] * 9)}, [])
    item = MANIFEST[0]
    res = run_bytes((INVOICE_DIR / item["file"]).read_bytes(), item["file"])
    assert res["run"].summary_source == "template"
    assert res["run"].summary.startswith("Approved automatically.")


def test_template_summary_is_readable_for_system_error():
    ctx = RunContext(run_id=1, file_path=None, file_name="x.pdf", policy={})
    ctx.rules = [fail("R-SYS-01", "The extract step could not finish: Extraction service busy.", "high")]
    text = template_summary(ctx, decide(ctx.rules))
    assert text.startswith("Held for review.") and "busy" in text


# ----------------------------------------------------------------------------------------------- access
def test_passcode_gate(fresh, settings):
    settings.app_passcode = "letmein"
    with TestClient(app) as c:
        assert c.get("/api/health").status_code == 200  # health stays open for the platform
        assert c.get("/api/runs").status_code == 401
        assert c.get("/api/runs", headers={"X-Passcode": "wrong"}).status_code == 401
        assert c.get("/api/runs", headers={"X-Passcode": "letmein"}).status_code == 200
        assert c.get("/api/runs?passcode=letmein").status_code == 200  # EventSource / PDF links


def test_upload_rate_limit(fresh, settings):
    from app.ratelimit import upload_limiter

    upload_limiter.reset()
    settings.uploads_per_hour = 2
    good = (INVOICE_DIR / MANIFEST[1]["file"]).read_bytes()
    with TestClient(app) as c:
        files = [("files", (f"{i}.pdf", good, "application/pdf")) for i in range(3)]
        r = c.post("/api/runs", files=files).json()
        assert len(r["runs"]) == 2 and "limit" in r["rejected"][0]["error"]
    upload_limiter.reset()


def test_model_without_free_quota_fails_fast_with_a_clear_message(live):
    settings, sleeps = live
    settings.llm_model = "gemini-paid-only"
    err = LLMError("no_quota", "429 RESOURCE_EXHAUSTED ... limit: 0, model: gemini-paid-only")
    gem = FakeProvider("gemini", [err] * 3)
    use({"gemini": gem}, sleeps)
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    assert gem.calls == 1 and sleeps == []  # not retried
    msg = res["rules"]["R-SYS-01"].message
    assert "no free-tier quota" in msg and "gemini-test-model" in msg  # names the model that failed


def test_unknown_model_id_is_explained(live):
    settings, sleeps = live
    settings.llm_model = "gemini-typo"
    use({"gemini": FakeProvider("gemini", [LLMError("model_not_found", "404 models/gemini-typo is not found")])}, sleeps)
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    assert "was not found" in res["rules"]["R-SYS-01"].message and sleeps == []


def test_busy_message_carries_the_provider_reason(live):
    settings, sleeps = live
    use({"gemini": FakeProvider("gemini", [LLMError("server", "503 UNAVAILABLE. {'error': {'message': 'The model is overloaded.'}}")] * 3)}, sleeps)
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    msg = res["rules"]["R-SYS-01"].message
    assert "Extraction service busy" in msg and "The model is overloaded." in msg


def test_429_classification():
    from app.llm.providers import _no_quota
    assert _no_quota("Quota exceeded for metric: free_tier_requests, limit: 0, model: x")
    assert not _no_quota("Quota exceeded for metric: x, limit: 10, model: m. Please retry in 17s.")


# ----------------------------------------------------------------------------------------------- Groq as primary
class _Resp:
    def __init__(self, status, body, text=""):
        self.status_code, self._body, self.text, self.headers = status, body, text or json.dumps(body), {}

    def json(self):
        return self._body


def test_groq_primary_sends_images_and_text_layer(live, monkeypatch):
    settings, sleeps = live
    settings.llm_provider, settings.groq_api_key, settings.groq_model = "groq", "test-key", "vision-model"
    llm_router.set_test_providers(None, sleep=lambda s: sleeps.append(s))
    sent = {}

    def fake_post(url, json=None, timeout=None, headers=None):
        sent.update(json)
        body = {"choices": [{"message": {"content": __import__("json").dumps(GOOD_EXTRACTION)}}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 300}}
        return _Resp(200, body)

    import httpx
    monkeypatch.setattr(httpx, "post", fake_post)
    item = MANIFEST[0]
    res = run_bytes((INVOICE_DIR / item["file"]).read_bytes(), item["file"])
    parts = sent["messages"][1]["content"]
    assert sent["model"] == "vision-model" and sent["response_format"] == {"type": "json_object"}
    assert any(p["type"] == "image_url" and p["image_url"]["url"].startswith("data:image/jpeg;base64,") for p in parts)
    assert "SGP/26-27/0142" in parts[0]["text"]  # text layer included for digital PDFs
    assert res["run"].llm_provider == "groq" and res["run"].extraction_source == "live"
    assert res["run"].tokens_in == 900


def test_groq_wrong_model_is_explained(live, monkeypatch):
    settings, sleeps = live
    settings.llm_provider, settings.groq_api_key, settings.groq_model = "groq", "k", "nope"
    llm_router.set_test_providers(None, sleep=lambda s: sleeps.append(s))
    import httpx
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(404, {}, '{"error":{"code":"model_not_found"}}'))
    res = run_bytes(pdf_with_text("Fresh invoice"), "new.pdf")
    msg = res["rules"]["R-SYS-01"].message
    assert "'nope' was not found" in msg and "GROQ_MODEL" in msg


def test_document_type_variants_are_normalised():
    from app.llm.schema import Extraction
    assert Extraction.model_validate({"document_type": "Tax Invoice"}).document_type == "tax_invoice"
    assert Extraction.model_validate({"document_type": "PROFORMA INVOICE"}).document_type == "proforma"
    assert Extraction.model_validate({"document_type": "brochure"}).document_type == "other"


def test_reasoning_output_around_json_is_tolerated():
    from app.llm.providers import parse_json
    assert parse_json('<think>let me read the total…</think>\n{"total": 180776.00}')["total"] == Decimal("180776.00")
    assert parse_json('Here is the JSON:\n```json\n{"a": 1}\n```')["a"] == 1
    assert parse_json('Sure! {"a": 2} Hope that helps.')["a"] == 2
