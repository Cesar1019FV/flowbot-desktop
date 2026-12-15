"""Cualquier proveedor compatible con el SDK de OpenAI (Ollama Cloud, OpenAI, etc.)."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import config
from errors import LLMError
from llm.base import ImageInput, extract_json, llm_api_key, llm_base_url, llm_model

MAX_IMAGE_BYTES = 24 * 1024 * 1024
IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


class OpenAICompatibleLLM:
    name = "openai"

    def __init__(self, model: str = "", base_url: str = "") -> None:
        key = llm_api_key()
        if not key:
            raise LLMError(
                "falta la API key: créala en el .env como "
                f"{config.LLM_API_KEY_ENV}=... o rellena el campo de la pestaña Imágenes"
            )
        try:
            from openai import OpenAI
        except ImportError as exc:  # noqa: BLE001
            raise LLMError("falta el paquete openai: pip install -r requirements.txt") from exc

        self.base_url = (base_url or "").strip() or llm_base_url()
        self.model = llm_model(model)
        self._client = OpenAI(base_url=self.base_url, api_key=key, timeout=180.0)

    def json(self, system: str, user: str, image: ImageInput = None) -> Any:
        return extract_json(self._chat(system, user, temperature=0.4, image=image))

    def text(self, system: str, user: str, image: ImageInput = None) -> str:
        return self._chat(system, user, temperature=0.6, image=image).strip()

    def _chat(
        self,
        system: str,
        user: str,
        temperature: float,
        image: ImageInput = None,
    ) -> str:
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": _user_content(user, image)},
                ],
                temperature=temperature,
            )
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"{type(exc).__name__}: {str(exc)[:300]}") from exc

        content = (response.choices[0].message.content or "").strip()
        if not content:
            raise LLMError("el modelo devolvió una respuesta vacía")
        return content


def _user_content(user: str, image: ImageInput) -> str | list[dict[str, Any]]:
    """Mensaje de texto normal, o bloques texto + una o varias imágenes."""
    if image is None:
        return user
    if isinstance(image, (str, Path)):
        paths = [Path(image)]
    else:
        paths = [Path(item) for item in image]
    paths = [path for path in paths if path is not None]
    if not paths:
        return user
    return [
        {"type": "text", "text": user},
        *[_image_part(path) for path in paths],
    ]


def _image_part(path: Path) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": _data_url(path)}}


def _data_url(path: Path) -> str:
    """Imagen local como data URL base64 (Ollama no acepta URLs http)."""
    path = Path(path).expanduser()
    mime = IMAGE_MIME.get(path.suffix.lower())
    if mime is None:
        raise LLMError(f"formato de imagen no compatible: {path.suffix or 'sin extensión'}")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise LLMError(f"no puedo leer la imagen de referencia: {path.name}") from exc
    if size > MAX_IMAGE_BYTES:
        raise LLMError(
            f"la imagen de referencia ocupa {size / 1024 / 1024:.1f} MB; el máximo son 24 MB"
        )
    try:
        payload = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError as exc:
        raise LLMError(f"no puedo leer la imagen de referencia: {path.name}") from exc
    return f"data:{mime};base64,{payload}"
