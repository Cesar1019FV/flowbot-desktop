"""Paso 6: ZIP, vídeo explícito con subtítulos y bloque SEO."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import config
import runner
from plan import store
from plan.models import SubtitleStyle
from ui.widgets import open_in_explorer

MODE_OPTIONS = (
    ("Sin subtítulos", ""),
    ("Karaoke · el texto se acumula", "karaoke"),
    ("Palabra a palabra", "word"),
    ("Bloque de 3-5 palabras", "chunk"),
)
PRESET_OPTIONS = (
    ("TikTok · dorado", "tiktok"),
    ("Reels · cian", "reels"),
    ("Shorts · amarillo", "shorts"),
)
POSITION_OPTIONS = (("Del estilo", ""),) + tuple(
    (label, code) for code, label in config.SUBTITLE_POSITION_LABELS.items()
)


class OutputPage(ttk.Frame):
    def __init__(self, master, window) -> None:
        super().__init__(master, padding=16, style="Page.TFrame")
        self.window = window
        self._buttons: list[ttk.Button] = []
        self._photos: list[tk.PhotoImage] = []
        self._samples: list[tuple[str, str, str, bool]] = []
        self._build()

    def _build(self) -> None:
        ttk.Label(self, text="6 · Salidas", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self,
            text="Elige qué quieres obtener. El vídeo solo se procesa cuando lo pides.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(2, 12))

        files = ttk.LabelFrame(self, text="Archivos", padding=12)
        files.pack(fill="x")

        bar = ttk.Frame(files)
        bar.pack(fill="x")
        zip_button = ttk.Button(bar, text="Crear ZIP de imágenes", command=self._zip)
        zip_button.pack(side="left", padx=(0, 8))
        video_button = ttk.Button(
            bar, text="Obtener vídeo con audio", style="Accent.TButton", command=self._video
        )
        video_button.pack(side="left")
        self._buttons.extend([zip_button, video_button])

        ttk.Label(
            files,
            text="ZIP: imágenes + plan + prompts + SEO + CSV.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(8, 0))
        ttk.Label(
            files,
            text=(
                "Vídeo: una sola pasada con los frames exactos del guion, el audio "
                "y el zoom suave que pidió el guion para cada imagen. La barra de "
                "progreso y el registro muestran el avance."
            ),
            style="Muted.TLabel",
            wraplength=880,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))

        self._build_subtitles()

        seo = ttk.LabelFrame(self, text="Descripción y keywords para publicar", padding=12)
        seo.pack(fill="both", expand=True, pady=(12, 0))

        bar = ttk.Frame(seo)
        bar.pack(fill="x")
        seo_button = ttk.Button(bar, text="Generar SEO", command=self._seo)
        seo_button.pack(side="left")
        copy_button = ttk.Button(bar, text="Copiar al portapapeles", command=self._copy)
        copy_button.pack(side="left", padx=(8, 0))
        self._buttons.extend([seo_button, copy_button])

        box = ttk.Frame(seo)
        box.pack(fill="both", expand=True, pady=(8, 0))
        self.seo_text = tk.Text(
            box,
            height=8,
            wrap="word",
            state="disabled",
            relief="solid",
            borderwidth=1,
            padx=8,
            pady=6,
            background="#ffffff",
        )
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.seo_text.yview)
        self.seo_text.configure(yscrollcommand=scroll.set)
        self.seo_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.status = ttk.Label(self, text="Sin proyecto.", style="Subtitle.TLabel")
        self.status.pack(anchor="w", pady=(10, 0))

    # ------------------------------------------------------- subtítulos
    def _build_subtitles(self) -> None:
        card = ttk.LabelFrame(self, text="Subtítulos quemados en el vídeo", padding=12)
        card.pack(fill="x", pady=(12, 0))

        row = ttk.Frame(card)
        row.pack(fill="x")
        self.mode = self._combo(row, "Tipo", MODE_OPTIONS, width=28, pad=(0, 12))
        self.preset = self._combo(row, "Estilo", PRESET_OPTIONS, width=16, pad=(0, 12))
        self.uppercase = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Mayúsculas", variable=self.uppercase).pack(
            side="left", padx=(0, 12), pady=(14, 0)
        )
        self.pop = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Resalte más grande (pop)", variable=self.pop).pack(
            side="left", padx=(0, 12), pady=(14, 0)
        )
        self.export_srt = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Exportar también .srt", variable=self.export_srt).pack(
            side="left", pady=(14, 0)
        )

        row = ttk.Frame(card)
        row.pack(fill="x", pady=(6, 0))
        self.font_size = self._entry(row, "Tamaño px", 6)
        self.highlight_color = self._entry(row, "Color resalte", 10)
        self.outline_width = self._entry(row, "Contorno", 4)
        self.max_lines = self._entry(row, "Líneas", 4)
        self.words_per_line = self._entry(row, "Por línea", 4)
        self.position = self._combo(row, "Posición", POSITION_OPTIONS, width=14)

        row = ttk.Frame(card)
        row.pack(fill="x", pady=(8, 0))
        preview = ttk.Button(
            row, text="Ver muestra", style="Ghost.TButton", command=self._preview
        )
        preview.pack(side="left", padx=(0, 8))
        folder = ttk.Button(
            row,
            text="Abrir muestras",
            style="Ghost.TButton",
            command=lambda: open_in_explorer(config.PREVIEW_DIR),
        )
        folder.pack(side="left")
        self._buttons.extend([preview, folder])

        ttk.Label(
            card,
            text=(
                "Un campo vacío usa lo que diga el estilo. La muestra se pinta sobre una "
                "imagen real del proyecto, con las palabras reales de la transcripción: "
                "no toca el vídeo ni gasta créditos."
            ),
            style="Muted.TLabel",
            wraplength=880,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

    def _combo(self, parent, label: str, options, width: int, pad=(0, 12)):
        frame = ttk.Frame(parent)
        frame.pack(side="left", padx=pad)
        ttk.Label(frame, text=label, style="Muted.TLabel").pack(anchor="w")
        var = tk.StringVar(value=options[0][0])
        ttk.Combobox(
            frame,
            textvariable=var,
            values=[text for text, _code in options],
            width=width,
            state="readonly",
        ).pack(anchor="w")
        return var

    def _entry(self, parent, label: str, width: int) -> ttk.Entry:
        frame = ttk.Frame(parent)
        frame.pack(side="left", padx=(0, 12))
        ttk.Label(frame, text=label, style="Muted.TLabel").pack(anchor="w")
        entry = ttk.Entry(frame, width=width)
        entry.pack(anchor="w")
        entry.insert(0, "")
        return entry

    # ------------------------------------------------------------ acciones
    def _folder_matches_project(self) -> bool:
        folder = self.window.input_page.out.get().strip()
        if not folder or not self.window.work_dir:
            return True
        try:
            same = Path(folder).expanduser().resolve() == self.window.work_dir.resolve()
        except OSError:
            same = False
        if not same:
            messagebox.showwarning(
                "Carpeta distinta",
                "La carpeta escrita no es el proyecto cargado.\n"
                "Pulsa «Transcribir y planificar» o elige la carpeta del proyecto.",
            )
        return same

    def _zip(self) -> None:
        if self._folder_matches_project():
            self.window.run(runner.make_zip, "Creando ZIP…")

    def _video(self) -> None:
        if not self._folder_matches_project():
            return
        project = self.window.project
        if not project:
            messagebox.showwarning("Sin proyecto", "Crea primero el plan.")
            return
        missing = store.missing_slots(project)
        if missing:
            messagebox.showwarning(
                "Faltan imágenes",
                f"Faltan {len(missing)} de {len(project.slots)} imágenes.\n"
                "Genéralas o usa el modo manual antes de montar el vídeo.",
            )
            return

        style = self._style_from_form()
        project.subtitles = style
        store.save(project)

        detail = "con subtítulos quemados" if style.enabled else "sin subtítulos"
        if style.enabled and style.export_srt:
            detail += " y un .srt aparte"
        if not messagebox.askyesno(
            "Obtener vídeo con audio",
            f"Se montará el vídeo {detail}.\n"
            "El render puede tardar varios minutos y usa CPU.\n¿Empezar ahora?",
        ):
            return
        self.window.run(runner.render_video, "Renderizando vídeo con audio…")

    def _preview(self) -> None:
        if not self._folder_matches_project():
            return
        project = self.window.project
        if not project:
            messagebox.showwarning("Sin proyecto", "Crea primero el plan.")
            return
        if not project.transcript_path.exists():
            messagebox.showwarning(
                "Sin transcripción",
                "La muestra necesita las palabras de la transcripción.\n"
                "Ejecuta primero «Transcribir y planificar».",
            )
            return
        style = self._style_from_form()
        style.enabled = True
        self.window.run_task(
            runner.preview_subtitles,
            (str(self.window.work_dir), style.to_dict()),
            "Pintando la muestra de subtítulos…",
        )

    def show_preview(self, event: dict) -> None:
        """Abre la ventana con las cuatro fotos de muestra."""
        paths = [str(item) for item in event.get("paths") or []]
        labels = [str(item) for item in event.get("labels") or []]
        modes = [str(item) for item in event.get("modes") or []]
        pops = [bool(item) for item in event.get("pop") or []]
        if not paths:
            return
        self._samples = list(zip(paths, labels, modes, pops))

        window = tk.Toplevel(self.window.root)
        window.title("Cómo se verían los subtítulos")
        window.transient(self.window.root)
        ttk.Label(
            window,
            text="Cuatro formas del mismo momento, sobre una imagen real del proyecto.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", padx=14, pady=(12, 8))

        grid = ttk.Frame(window)
        grid.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        self._photos = []
        for index, (path, label, _mode, _pop) in enumerate(self._samples):
            cell = ttk.Frame(grid)
            cell.grid(row=index // 2, column=index % 2, padx=6, pady=6)
            image = tk.PhotoImage(file=path)
            self._photos.append(image)
            ttk.Label(cell, image=image).pack()
            line = ttk.Frame(cell)
            line.pack(fill="x", pady=(4, 0))
            ttk.Label(line, text=label, style="Muted.TLabel").pack(side="left")
            ttk.Button(
                line, text="Usar", width=6, command=lambda i=index: self._use(i)
            ).pack(side="right")

        ttk.Button(window, text="Cerrar", command=window.destroy).pack(pady=(0, 12))
        self.status.configure(text="Muestra generada. Pulsa «Usar» para aplicar un tipo.")

    def _use(self, index: int) -> None:
        if index >= len(self._samples):
            return
        _path, _label, mode, pop = self._samples[index]
        self._set_combo(self.mode, MODE_OPTIONS, mode)
        self.pop.set(pop)
        if pop:
            self.uppercase.set(True)
        self.status.configure(text="Tipo de subtítulo aplicado.")

    def _seo(self) -> None:
        if self._folder_matches_project():
            self.window.run(runner.generate_seo, "Generando descripción y keywords…")

    def _copy(self) -> None:
        content = self.seo_text.get("1.0", "end").strip()
        if not content:
            return
        self.clipboard_clear()
        self.clipboard_append(content)
        self.status.configure(text="SEO copiado al portapapeles.")

    # ------------------------------------------------------------- estilo
    def _style_from_form(self) -> SubtitleStyle:
        """Convierte el formulario en estilo; vacío = lo que diga el preset."""
        project = self.window.project
        height = getattr(project, "height", 1080) or 1080
        font_size = _int_or_none(self.font_size.get())
        pop = bool(self.pop.get())
        highlight = 0
        if pop:
            highlight = int((font_size or height * config.SUBTITLE_FONT_SIZE_FRAC)
                            * config.SUBTITLE_POP_FACTOR)
        return SubtitleStyle(
            enabled=bool(_code(self.mode, MODE_OPTIONS)),
            mode=_code(self.mode, MODE_OPTIONS) or "karaoke",
            preset=_code(self.preset, PRESET_OPTIONS) or "tiktok",
            font_size=font_size,
            highlight_color=_hex_or_empty(self.highlight_color.get()),
            outline_width=_int_or_none(self.outline_width.get()),
            max_lines=_int_or_none(self.max_lines.get()),
            words_per_line=_int_or_none(self.words_per_line.get()),
            position=_code(self.position, POSITION_OPTIONS),
            uppercase=bool(self.uppercase.get()),
            highlight_size=highlight or None,
            export_srt=bool(self.export_srt.get()),
        )

    def apply_style(self, style: SubtitleStyle | None) -> None:
        if style is None:
            return
        self._set_combo(self.mode, MODE_OPTIONS, style.mode if style.enabled else "")
        self._set_combo(self.preset, PRESET_OPTIONS, style.preset)
        self._set_combo(self.position, POSITION_OPTIONS, style.position)
        _set_entry(self.font_size, style.font_size)
        _set_entry(self.outline_width, style.outline_width)
        _set_entry(self.max_lines, style.max_lines)
        _set_entry(self.words_per_line, style.words_per_line)
        _set_entry(self.highlight_color, style.highlight_color)
        self.uppercase.set(bool(style.uppercase))
        self.pop.set(bool(style.highlight_size))
        self.export_srt.set(bool(style.export_srt))

    @staticmethod
    def _set_combo(var: tk.StringVar, options, code: str) -> None:
        var.set(next((text for text, value in options if value == code), options[0][0]))

    # ------------------------------------------------------------- estado
    def set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        for button in self._buttons:
            button.configure(state=state)

    def refresh(self) -> None:
        project = self.window.project
        if not project:
            self.status.configure(text="Sin proyecto.")
            self._set_text("")
            return

        seo = project.seo
        if seo.title or seo.description or seo.keywords:
            self._set_text(
                f"TÍTULO\n{seo.title}\n\nDESCRIPCIÓN\n{seo.description}\n\nKEYWORDS\n{seo.keywords}"
            )
        else:
            self._set_text("")

        zip_state = "sí" if project.zip_path.exists() else "no"
        video_state = "sí" if project.video_path.exists() else "no"
        style = project.subtitles
        subs_state = "no"
        if style.enabled:
            subs_state = config.SUBTITLE_MODE_LABELS.get(style.mode, style.mode)
        self.status.configure(
            text=(
                f"{len(project.slots)} imágenes · ZIP: {zip_state} · "
                f"vídeo: {video_state} · subtítulos: {subs_state} · "
                f"SEO: {'sí' if seo.title else 'no'}"
            )
        )

    def snapshot(self) -> dict:
        style = self._style_from_form()
        return style.to_dict()

    def restore(self, data: dict) -> None:
        if not data:
            return
        self.apply_style(SubtitleStyle.from_dict(data))

    def _set_text(self, content: str) -> None:
        self.seo_text.configure(state="normal")
        self.seo_text.delete("1.0", "end")
        self.seo_text.insert("1.0", content)
        self.seo_text.configure(state="disabled")


def _code(var: tk.StringVar, options, default: str = "") -> str:
    label = var.get()
    for text, code in options:
        if text == label:
            return code
    return default


def _int_or_none(raw: str) -> int | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _hex_or_empty(raw: str) -> str:
    """Acepta `#RRGGBB` o `RRGGBB`; cualquier otra cosa deja mandar al estilo."""
    text = (raw or "").strip().lstrip("#")
    if len(text) != 6:
        return ""
    try:
        int(text, 16)
    except ValueError:
        return ""
    return f"#{text.upper()}"


def _set_entry(entry: ttk.Entry, value: object) -> None:
    entry.delete(0, "end")
    if value is None:
        return
    entry.insert(0, str(value))
