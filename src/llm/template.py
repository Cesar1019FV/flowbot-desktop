"""Proveedor sin IA: mantiene el pipeline funcionando sin API key."""

from __future__ import annotations

from typing import Any

from errors import LLMError


class TemplateLLM:
    name = "template"

    def json(self, system: str, user: str, image: Any = None) -> Any:
        raise LLMError("el proveedor 'template' no llama a ninguna IA")

    def text(self, system: str, user: str, image: Any = None) -> str:
        raise LLMError("el proveedor 'template' no llama a ninguna IA")
