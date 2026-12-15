"""Interfaz común de proveedores, fábrica, ajustes y parseo de JSON."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Protocol, Sequence

import config
from errors import LLMError

ImageInput = Path | Sequence[Path] | None


class LLM(Protocol):
    name: str

    def json(self, system: str, user: str, image: ImageInput = None) -> Any: ...

    def text(self, system: str, user: str, image: ImageInput = None) -> str: ...


def create(provider: str, model: str = "", base_url: str = "") -> LLM:
    if provider == "openai":
        from llm.openai_compatible import OpenAICompatibleLLM

        return OpenAICompatibleLLM(model=model, base_url=base_url)
    from llm.template import TemplateLLM

    return TemplateLLM()


def llm_api_key() -> str:
    from_env = os.environ.get(config.LLM_API_KEY_ENV, "").strip()
    if from_env:
        return from_env
    return config.setting("llm_api_key")


def llm_base_url() -> str:
    from_env = os.environ.get(config.LLM_BASE_URL_ENV, "").strip()
    if from_env:
        return from_env
    return config.setting("llm_base_url") or config.LLM_BASE_URL


def llm_model(model: str = "") -> str:
    if model.strip():
        return model.strip()
    from_env = os.environ.get(config.LLM_MODEL_ENV, "").strip()
    if from_env:
        return from_env
    return config.setting("llm_model") or config.LLM_MODEL


def extract_json(text: str) -> Any:
    """Los modelos no siempre garantizan salida estructurada: limpia y parsea."""
    raw = (text or "").strip()
    if not raw:
        raise LLMError("la respuesta vino vacía")
    try:
        return json.loads(raw)
    except ValueError:
        pass

    candidate = _slice_json(raw)
    if candidate is None:
        raise LLMError("la respuesta no contiene un objeto JSON")
    try:
        return json.loads(candidate)
    except ValueError as exc:
        raise LLMError(f"JSON inválido: {exc}") from exc


def _slice_json(text: str) -> str | None:
    starts = [position for position in (text.find("{"), text.find("[")) if position >= 0]
    if not starts:
        return None
    start = min(starts)
    opening = text[start]
    closing = "}" if opening == "{" else "]"

    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None
