"""Modo manual: exporta los bloques de prompts para pegarlos en Flow."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Sequence

Log = Callable[[str], None]

README = """MODO MANUAL
===========

Cada archivo prompts_bloque_XX.txt contiene la instrucción para Flow y una
línea por escena (`s001: prompt`). El patrón base del personaje y del estilo
ya va dentro de cada línea, así que no hay que pegar nada más.

1. Abre cada archivo prompts_bloque_XX.txt.
2. Adjunta la imagen de referencia en Flow.
3. Pega el contenido completo en Flow.
4. Guarda cada imagen en la carpeta 'images' con el nombre que aparece
   al inicio de su línea:

       s001.png
       s002.png
       ...

5. Cuando tengas todas, pulsa "Obtener vídeo con audio" en FlowBot.
"""


def export(
    work_dir: Path,
    blocks: Sequence[str],
    log: Log | None = None,
) -> list[Path]:
    log = log or (lambda _message: None)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    for number, content in enumerate(blocks, start=1):
        path = work_dir / f"prompts_bloque_{number:02d}.txt"
        path.write_text(content.strip() + "\n", encoding="utf-8")
        written.append(path)

    (work_dir / "LEEME.txt").write_text(README, encoding="utf-8")
    log(f"Exportados {len(written)} bloques de prompts.")
    return written
