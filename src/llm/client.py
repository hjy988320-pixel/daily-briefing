"""Google Gemini API wrapper using google-genai with retries, throttling, and fallback models."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)


def _strip_json_fences(raw_text: str) -> str:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


class GeminiClient:
    """Thin resilient wrapper over google-genai for structured JSON generation."""

    def __init__(
        self,
        api_key: str,
        primary_model: str = "gemini-3.5-flash",
        fallback_models: list[str] | None = None,
        call_interval_seconds: float = 2.0,
        max_output_tokens: int = 8192,
    ) -> None:
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=180_000),
        )
        self.models = [primary_model] + [
            m for m in (fallback_models or []) if m != primary_model
        ]
        self.call_interval_seconds = call_interval_seconds
        self.max_output_tokens = max_output_tokens
        self._last_call_ts: float = 0.0

    def _throttle(self) -> None:
        if self._last_call_ts <= 0:
            return
        elapsed = time.monotonic() - self._last_call_ts
        remaining = self.call_interval_seconds - elapsed
        if remaining > 0:
            time.sleep(remaining)

    def generate_json(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.35,
    ) -> dict[str, Any]:
        """Call Gemini and parse JSON response, retrying transient errors and model fallbacks."""
        last_error: Exception | None = None
        retry_delays = (5, 15)

        for pass_idx in range(2):
            if pass_idx > 0:
                logger.warning("All models busy on pass 1; cooling down 12s before pass 2...")
                time.sleep(12)
            for model_idx, model_name in enumerate(self.models):
                has_more_fallbacks = (model_idx < len(self.models) - 1) or (pass_idx == 0)
                for attempt in range(len(retry_delays) + 1):
                    self._throttle()
                    try:
                        config_kwargs: dict[str, Any] = {
                            "response_mime_type": "application/json",
                            "temperature": temperature,
                            "max_output_tokens": self.max_output_tokens,
                        }
                        if system_instruction:
                            config_kwargs["system_instruction"] = system_instruction

                        response = self.client.models.generate_content(
                            model=model_name,
                            contents=prompt,
                            config=types.GenerateContentConfig(**config_kwargs),
                        )
                        self._last_call_ts = time.monotonic()
                        cleaned = _strip_json_fences(response.text or "")
                        return json.loads(cleaned)
                    except Exception as exc:
                        self._last_call_ts = time.monotonic()
                        last_error = exc
                        msg = str(exc).lower()
                        is_overloaded = any(
                            token in msg
                            for token in ("503", "unavailable", "high demand")
                        )
                        if is_overloaded and has_more_fallbacks:
                            logger.warning(
                                "Gemini model %s is overloaded (%s); switching immediately to next fallback.",
                                model_name,
                                exc,
                            )
                            break

                        is_transient = any(
                            token in msg
                            for token in ("429", "quota", "rate", "500", "502", "503", "504", "timeout")
                        )
                        if is_transient and attempt < len(retry_delays):
                            delay = retry_delays[attempt]
                            logger.warning(
                                "Gemini call failed on %s (attempt %d): %s; retrying in %ds",
                                model_name,
                                attempt + 1,
                                exc,
                                delay,
                            )
                            time.sleep(delay)
                            continue
                        logger.warning("Gemini model %s failed: %s; trying next fallback if any", model_name, exc)
                        break

        raise RuntimeError(f"All Gemini models failed: {last_error}")
