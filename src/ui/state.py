"""Caché de configuración de la interfaz.

Guarda en ui.json todo lo que el usuario configura en las pestañas: última
carpeta, audio, idioma, Whisper, FPS, formato, tramos, proveedor, modelo,
lote, estilo, pestaña y geometría de la ventana.

Nunca guarda la API key: eso vive en settings.json.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import config

DEFAULTS: dict[str, Any] = {
    "version": 1,
    "last_tab": 0,
    "window": "",
    "last_project": "",
    "recent_projects": [],
    "input": {
        "audio": "",
        "work_dir": str(Path.home() / "Videos" / "FlowBot"),
        "title": "",
        "language": "",
        "whisper": config.DEFAULT_WHISPER_MODEL,
        "fps": str(config.DEFAULT_FPS),
        "aspect": config.DEFAULT_ASPECT,
        "zones": ["1–3", "1–5", "3–5"],
    },
    "reference": {
        "image": "",
    },
    "images": {
        "provider": "openai",
        "batch": str(config.BATCH_SIZE),
        "style": "",
    },
}


def path() -> Path:
    return config.UI_PATH


def load(target: Path | None = None) -> dict[str, Any]:
    source = Path(target) if target else path()
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    merged = _merge(DEFAULTS, data)
    merged["recent_projects"] = [
        str(item) for item in merged.get("recent_projects", []) if isinstance(item, str)
    ][:12]
    return merged


def save(data: dict[str, Any], target: Path | None = None) -> None:
    destination = Path(target) if target else path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, destination)


def _merge(base: Any, extra: Any) -> Any:
    if isinstance(base, dict):
        result = dict(base)
        if isinstance(extra, dict):
            for key, value in extra.items():
                if isinstance(result.get(key), dict):
                    result[key] = _merge(result[key], value)
                else:
                    result[key] = value
        return result
    return extra if extra is not None else base
