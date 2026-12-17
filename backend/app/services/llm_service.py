"""Groq adapter. The ONLY module that imports groq.

Uses the official groq SDK (installed 1.7.0): Groq(api_key=..., timeout=...).chat.completions.create(
model=..., messages=[...], temperature=..., response_format={"type": "json_object"}).
JSON mode is requested but not assumed: output is always validated with Pydantic; one repair
retry on the primary model, then one attempt on the fallback model, then LLMError (-> HTTP 502).
"""
from __future__ import annotations

import json
import re
from typing import Optional, Type

from pydantic import BaseModel, ValidationError

from ..config import Settings


class LLMError(Exception):
    pass


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in model output")
    return json.loads(text[start : end + 1])


class GroqLLM:
    def __init__(self, settings: Settings):
        self._api_key = settings.groq_api_key.strip()
        self.model = settings.groq_model
        self.fallback_model = settings.groq_fallback_model
        self.timeout = settings.groq_timeout_seconds
        self._client = None

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def _get_client(self):
        if self._client is None:
            from groq import Groq

            self._client = Groq(api_key=self._api_key, timeout=self.timeout)
        return self._client

    def _chat(self, model: str, messages: list[dict], temperature: float) -> str:
        client = self._get_client()
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                response_format={"type": "json_object"},
            )
        except Exception as e:  # noqa: BLE001
            # Some models reject JSON mode; retry once without it.
            if "response_format" in str(e) or "json" in str(e).lower():
                resp = client.chat.completions.create(model=model, messages=messages, temperature=temperature)
            else:
                raise
        return resp.choices[0].message.content or ""

    def generate(self, system: str, user: str, schema: Type[BaseModel], temperature: float = 0.2) -> tuple[BaseModel, str]:
        """Return (validated object, model_used). Raises LLMError with a readable message."""
        if not self.configured:
            raise LLMError("GROQ_API_KEY is not configured.")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        errors: list[str] = []
        attempts = [(self.model, False), (self.model, True), (self.fallback_model, False)]
        last_output: Optional[str] = None
        for model, repair in attempts:
            if not model:
                continue
            msgs = list(messages)
            if repair and last_output is not None:
                msgs += [
                    {"role": "assistant", "content": last_output[:6000]},
                    {
                        "role": "user",
                        "content": "Your previous output was not valid JSON for the required schema "
                        f"({errors[-1][:400] if errors else 'invalid'}). Return ONLY one corrected JSON object "
                        "matching the schema exactly.",
                    },
                ]
            try:
                out = self._chat(model, msgs, temperature)
            except Exception as e:  # noqa: BLE001
                msg = str(e).replace(self._api_key, "***")[:300]
                errors.append(f"{model}: {type(e).__name__}: {msg}")
                continue
            last_output = out
            try:
                return schema.model_validate(_extract_json(out)), model
            except (ValueError, ValidationError) as e:
                errors.append(f"{model}: invalid output: {str(e)[:300]}")
        raise LLMError("The language model did not return a valid brief. " + " | ".join(errors))
