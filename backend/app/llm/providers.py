"""LLM providers. The pipeline talks to `LLMProvider` only; SDKs are imported here and nowhere else.

GeminiProvider: native PDF input + response_schema (JSON mode).
GroqProvider:   OpenAI-compatible chat API over httpx; no PDF input, so rendered page images are sent instead.
"""
from __future__ import annotations

import base64
import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import httpx

from ..config import Settings
from .schema import GEMINI_SCHEMA, SYSTEM_PROMPT, USER_PROMPT


class LLMError(Exception):
    """kind: not_configured | rate_limited | server | auth | timeout | bad_response | other"""

    def __init__(self, kind: str, message: str, retry_after: float | None = None, provider: str = ""):
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after
        self.provider = provider

    @property
    def retryable(self) -> bool:
        return self.kind in ("rate_limited", "server", "timeout")


@dataclass
class LLMResult:
    provider: str
    model: str
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    data: Any = None
    extra: dict = field(default_factory=dict)


class LLMProvider(ABC):
    name = "base"

    @property
    @abstractmethod
    def model(self) -> str: ...

    @abstractmethod
    def configured(self) -> bool: ...

    @abstractmethod
    def extract(self, pdf_bytes: bytes, page_images: list[bytes], schema: dict,
                correction: str | None = None) -> LLMResult: ...

    @abstractmethod
    def explain(self, prompt: str) -> LLMResult: ...


def _retry_after_from_text(text: str) -> float | None:
    m = re.search(r"retry[_ ]?delay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", text, re.I) or \
        re.search(r"retry in (\d+(?:\.\d+)?)\s*s", text, re.I)
    return float(m.group(1)) if m else None


def _no_quota(text: str) -> bool:
    """A 429 whose quota limit is 0 means the model isn't available to this key/tier at all: retrying can't help."""
    t = text.lower()
    return bool(re.search(r"limit['\"]?\s*[:=]\s*['\"]?0", t)) or "limit: 0" in t


def short_error(text: str, n: int = 220) -> str:
    """The useful part of a provider error, one line, for logs and the UI. Never contains the API key."""
    t = " ".join(str(text).split())
    m = re.search(r"'message':\s*'([^']+)'", t) or re.search(r'"message":\s*"([^"]+)"', t)
    if m:
        t = m.group(1)
    t = re.sub(r"key=[A-Za-z0-9_\-]+", "key=***", t)
    return t[:n] + ("…" if len(t) > n else "")


def parse_json(text: str) -> Any:
    """Parse model JSON exactly (Decimal for floats). Tolerates a ```json fence, a reasoning model's
    <think>…</think> block, and short text before or after the JSON object."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S | re.I).strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t, parse_float=Decimal)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(t[start:end + 1], parse_float=Decimal)


# ------------------------------------------------------------------------------------------------ Gemini
class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = None

    @property
    def model(self) -> str:
        return self.settings.llm_model

    def configured(self) -> bool:
        return bool(self.settings.gemini_api_key and self.settings.llm_model)

    def _get_client(self):
        if self._client is None:
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self.settings.gemini_api_key,
                http_options=types.HttpOptions(timeout=int(self.settings.llm_timeout_seconds * 1000)),
            )
        return self._client

    def _call(self, contents: list, config_kwargs: dict) -> LLMResult:
        if not self.configured():
            raise LLMError("not_configured", "Gemini is not configured (GEMINI_API_KEY / LLM_MODEL).", provider=self.name)
        from google.genai import errors, types

        started = time.perf_counter()
        try:
            resp = self._get_client().models.generate_content(
                model=self.model, contents=contents, config=types.GenerateContentConfig(**config_kwargs))
        except errors.APIError as exc:
            code = getattr(exc, "code", 0) or 0
            text = str(exc)
            if code == 429:
                if _no_quota(text):
                    raise LLMError("no_quota", text, provider=self.name) from exc
                raise LLMError("rate_limited", text, _retry_after_from_text(text), self.name) from exc
            if code == 404 or ("not found" in text.lower() and "model" in text.lower()):
                raise LLMError("model_not_found", text, provider=self.name) from exc
            if code in (401, 403) or "API key not valid" in text:
                raise LLMError("auth", text, provider=self.name) from exc
            if code >= 500:
                raise LLMError("server", text, provider=self.name) from exc
            raise LLMError("other", text, provider=self.name) from exc
        except (httpx.TimeoutException, TimeoutError) as exc:
            raise LLMError("timeout", f"Gemini timed out: {exc}", provider=self.name) from exc
        except Exception as exc:  # network etc.
            raise LLMError("other", f"Gemini call failed: {exc}", provider=self.name) from exc
        usage = getattr(resp, "usage_metadata", None)
        text = resp.text or ""
        if not text:
            raise LLMError("bad_response", "Gemini returned an empty response.", provider=self.name)
        return LLMResult(
            provider=self.name, model=self.model, text=text,
            tokens_in=int(getattr(usage, "prompt_token_count", 0) or 0),
            tokens_out=int(getattr(usage, "candidates_token_count", 0) or 0),
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    def extract(self, pdf_bytes, page_images, schema, correction=None) -> LLMResult:
        from google.genai import types

        prompt = USER_PROMPT if not correction else (
            USER_PROMPT + "\n\nYour previous answer failed validation:\n" + correction + "\nReturn corrected JSON.")
        contents = [types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"), prompt]
        res = self._call(contents, dict(system_instruction=SYSTEM_PROMPT, temperature=0,
                                        response_mime_type="application/json", response_schema=schema))
        return res

    def explain(self, prompt: str) -> LLMResult:
        return self._call([prompt], dict(temperature=0.2, max_output_tokens=400))


# ------------------------------------------------------------------------------------------------ Groq
class GroqProvider(LLMProvider):
    name = "groq"
    URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def model(self) -> str:
        return self.settings.groq_model

    def configured(self) -> bool:
        return bool(self.settings.groq_api_key and self.settings.groq_model)

    def _post(self, payload: dict) -> LLMResult:
        if not self.configured():
            raise LLMError("not_configured", "Groq is not configured (GROQ_API_KEY / GROQ_MODEL).", provider=self.name)
        started = time.perf_counter()
        try:
            r = httpx.post(self.URL, json=payload, timeout=self.settings.llm_timeout_seconds,
                           headers={"Authorization": f"Bearer {self.settings.groq_api_key}"})
        except httpx.TimeoutException as exc:
            raise LLMError("timeout", "Groq timed out.", provider=self.name) from exc
        except httpx.HTTPError as exc:
            raise LLMError("other", f"Groq call failed: {exc}", provider=self.name) from exc
        if r.status_code == 429:
            ra = r.headers.get("retry-after")
            raise LLMError("rate_limited", r.text[:500], float(ra) if ra and ra.replace(".", "").isdigit() else None,
                           self.name)
        if r.status_code in (401, 403):
            raise LLMError("auth", r.text[:500], provider=self.name)
        if r.status_code == 404 or "model_not_found" in r.text or "does not exist" in r.text:
            raise LLMError("model_not_found", r.text[:500], provider=self.name)
        if r.status_code == 400 and ("image" in r.text.lower() and ("support" in r.text.lower()
                                                                     or "vision" in r.text.lower())):
            raise LLMError("no_vision", r.text[:500], provider=self.name)
        if r.status_code >= 500:
            raise LLMError("server", r.text[:500], provider=self.name)
        if r.status_code >= 400:
            raise LLMError("other", r.text[:500], provider=self.name)
        body = r.json()
        usage = body.get("usage", {})
        text = body["choices"][0]["message"].get("content") or ""
        return LLMResult(provider=self.name, model=self.model, text=text,
                         tokens_in=int(usage.get("prompt_tokens", 0)), tokens_out=int(usage.get("completion_tokens", 0)),
                         latency_ms=int((time.perf_counter() - started) * 1000))

    def extract(self, pdf_bytes, page_images, schema, correction=None) -> LLMResult:
        from ..pipeline.read_document import text_layer

        text = text_layer(pdf_bytes, max(1, len(page_images)))
        prompt = (USER_PROMPT + "\nReturn one JSON object that follows this schema (OpenAPI style):\n" + json.dumps(schema)
                  + "\nThe page images are the source of truth.")
        if text:
            prompt += ("\nThe PDF's embedded text layer is included below to help with exact characters and numbers. "
                       "Use it, but take layout and meaning from the images.\n" + text)
        else:
            prompt += "\nThis is a scanned document with no text layer: read everything from the images."
        content: list[dict] = [{"type": "text", "text": prompt}]
        if correction:
            content.append({"type": "text", "text": "Your previous answer failed validation:\n" + correction})
        for img in page_images[:3]:
            content.append({"type": "image_url",
                            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(img).decode()}})
        return self._post({"model": self.model, "temperature": 0, "max_tokens": 4096,
                           "response_format": {"type": "json_object"},
                           "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                        {"role": "user", "content": content}]})

    def explain(self, prompt: str) -> LLMResult:
        return self._post({"model": self.model, "temperature": 0.2, "max_tokens": 400,
                           "messages": [{"role": "user", "content": prompt}]})


def build_provider(name: str, settings: Settings) -> LLMProvider | None:
    if name == "gemini":
        return GeminiProvider(settings)
    if name == "groq":
        return GroqProvider(settings)
    return None


__all__ = ["LLMProvider", "LLMResult", "LLMError", "GeminiProvider", "GroqProvider", "build_provider", "parse_json",
           "GEMINI_SCHEMA"]
