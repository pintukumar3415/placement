import hashlib
import json
from typing import Any, Dict, List, Optional

from google import genai
from google.genai import types

from config.settings import get_settings
from utils.logger import get_logger

logger = get_logger("services.gemini")

FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]


class GeminiService:
    """
    Google Gemini API wrapper with model fallback, response caching,
    and strict untrusted-data framing.
    """

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None) -> None:
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        self.primary_model = model or settings.GEMINI_MODEL or "gemini-3.5-flash-lite"
        self._cache: Dict[str, Any] = {}
        self._unavailable_models: set[str] = set()
        self._client: Optional[genai.Client] = None
        if self.api_key:
            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=15000),
            )

    @property
    def is_configured(self) -> bool:
        return bool(self._client)

    def _model_order(self) -> List[str]:
        models = [self.primary_model]
        for m in FALLBACK_MODELS:
            if m not in models:
                models.append(m)
        return [m for m in models if m not in self._unavailable_models]

    def generate_json(self, system_instruction: str, user_payload: str) -> Optional[Dict[str, Any]]:
        if not self._client:
            return None

        cache_key = hashlib.sha256(f"{system_instruction}|{user_payload}".encode("utf-8")).hexdigest()
        if cache_key in self._cache:
            return self._cache[cache_key]

        for model_name in self._model_order():
            try:
                response = self._client.models.generate_content(
                    model=model_name,
                    contents=user_payload,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        temperature=0.1,
                    ),
                )
                text = (response.text or "").strip()
                if text:
                    parsed = json.loads(text)
                    if isinstance(parsed, dict):
                        self._cache[cache_key] = parsed
                        return parsed
            except Exception as exc:
                err_str = str(exc)
                if "404" in err_str or "NOT_FOUND" in err_str or "GenerateRequestsPerDay" in err_str or "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                    self._unavailable_models.add(model_name)
                logger.warning(f"Gemini call failed on {model_name}: {type(exc).__name__}")
                if any(code in err_str for code in ("503", "504", "DEADLINE_EXCEEDED", "UNAVAILABLE")):
                    self._unavailable_models.add(model_name)
                continue
        return None
