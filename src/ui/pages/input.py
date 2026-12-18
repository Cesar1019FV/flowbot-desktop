"""Paso 1: audio de entrada y reglas de duración."""

from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import config
import runner
from errors import AppError
from plan import store
from plan.models import Project, default_zones
from ui.widgets import PathRow

DEFAULT_OUTPUT = Path.home() / "Videos" / "FlowBot"

LANGUAGES = (
    ("Auto (detectar)", ""),
    ("Español", "es"),
    ("English", "en"),
    ("Português", "pt"),
    ("Français", "fr"),
    ("Deutsch", "de"),
    ("Italiano", "it"),
)


class InputPage(ttk.Frame):
    def __init__(self, master, window) -> None:
        super().__init__(master, padding=16, style="Page.TFrame")
        self.window = window
        self._buttons: list[ttk.Button] = []
        self._syncing = False
        self._folder_touched = False
        self._channel_after: str | None = None
        self._build()

    # ------------------------------------------------------------- layout
    def _build(self) -> None:
        top = ttk.Frame(self, style="Page.TFrame")
        top.pack(fill="x", pady=(0, 10))

        text = ttk.Frame(top, style="Page.TFrame")
        text.pack(side="left", fill="x", expand=True)
        ttk.Label(text, text="1 · Audio y reglas", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            text,
            text=(
                "Elige el audio que quieres convertir en vídeo. La app lo transcribe y decide "
                "cuánto dura cada imagen según las pausas reales."
            ),
            style="Subtitle.TLabel",
            wraplength=620,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))

        side = ttk.Frame(top, style="Page.TFrame")
        side.pack(side="right", anchor="n")
        button = ttk.Button(
            side, text="Transcribir y planificar", style="Accent.TButton", command=self._plan
        )
        button.pack(anchor="e")
        self._buttons.append(button)
        self.status = ttk.Label(
            side,
            text="Sin proyecto cargado.",
            style="Subtitle.TLabel",
            wraplength=320,
            justify="right",
        )
        self.status.pack(anchor="e", pady=(4, 0))

        columns = ttk.Frame(self, style="Page.TFrame")
        columns.pack(fill="x")
        columns.columnconfigure(0, weight=3)
        columns.columnconfigure(1, weight=2)

        source = ttk.LabelFrame(columns, text="Origen y destino", padding=12)
        source.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        audio_types = " ".join(f"*{suffix}" for suffix in config.AUDIO_SUFFIXES)
        self.audio = PathRow(
            source,
            "Audio",
            filetypes=[("Audio", audio_types), ("Todos", "*.*")],
            on_commit=self._on_audio_commit,
        )
        self.audio.pack(fill="x")
        ttk.Label(
            source,
            text="El archivo que se escucha y se transcribe (mp3, wav, m4a…).",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 10))

        self.out = PathRow(
            source,
            "Carpeta",
            mode="dir",
            initial=str(DEFAULT_OUTPUT),
            on_commit=self._on_folder_picked,
        )
        self.out.pack(fill="x")
        ttk.Label(
            source,
            text=(
                "La carpeta es el proyecto: aquí viven el audio, el guion, las imágenes "
                "y el vídeo. Si ya tiene un proyecto, se abre solo."
            ),
            style="Muted.TLabel",
            wraplength=430,
            justify="left",
        ).pack(anchor="w", pady=(2, 10))

        title_row = ttk.Frame(source)
        title_row.pack(fill="x", pady=(0, 2))
        ttk.Label(title_row, text="Título", width=9).pack(side="left")
        self.video_title = tk.StringVar()
        ttk.Entry(title_row, textvariable=self.video_title).pack(
            side="left", fill="x", expand=True
        )
        ttk.Label(
            source,
            text=(
                "Opcional. Contexto para los prompts y el SEO; no se escribe dentro "
                "de la imagen."
            ),
            style="Muted.TLabel",
            wraplength=430,
            justify="left",
        ).pack(anchor="w", pady=(0, 10))

        ttk.Label(source, text="Prompt del canal (opcional)").pack(
            anchor="w", pady=(0, 2)
        )
        self.channel_text = tk.Text(
            source,
            height=4,
            wrap="word",
            relief="solid",
            borderwidth=1,
            padx=8,
            pady=6,
            background="#ffffff",
        )
        self.channel_text.pack(fill="x")
        self.channel_text.bind("<<Modified>>", self._on_channel_modified)
        ttk.Label(
            source,
            text=(
                "Se aplica al guion, el patrón base, los prompts, los bloques y el SEO. "
                "No cambia las reglas de duración, cobertura ni el idioma inglés de las "
                "imágenes. Cambiarlo borra prompts y SEO para regenerarlos con el nuevo "
                "criterio."
            ),
            style="Muted.TLabel",
            wraplength=430,
            justify="left",
        ).pack(anchor="w", pady=(2, 10))

        ttk.Label(
            source,
            text=(
                "Consejo: empieza con un audio de 30–60 s. Verás el plan completo en segundos "
                "y podrás ajustar las reglas antes de gastar créditos."
            ),
            style="Muted.TLabel",
            wraplength=430,
            justify="left",
        ).pack(anchor="w")

        settings = ttk.LabelFrame(columns, text="Ajustes", padding=12)
        settings.grid(row=0, column=1, sticky="nsew")

        grid = ttk.Frame(settings)
        grid.pack(fill="x")
        self.language = self._combo(grid, "Idioma del audio", [label for label, _ in LANGUAGES], 0, 0)
        self.fps = self._combo(
            grid, "FPS del vídeo", config.FPS_CHOICES, 0, 1, config.DEFAULT_FPS
        )
        self.whisper = self._combo(
            grid,
            "Modelo Whisper",
            [label for _, label in config.WHISPER_CHOICES],
            1,
            0,
            next(
                label
                for model, label in config.WHISPER_CHOICES
                if model == config.DEFAULT_WHISPER_MODEL
            ),
            editable=True,
            width=30,
        )
        self.aspect = self._combo(grid, "Formato", tuple(config.ASPECTS), 1, 1, config.DEFAULT_ASPECT)

        ttk.Label(
            settings,
            text="Whisper: large-v3 es el más potente (lento, mucha RAM); small es el equilibrio. "
            "Puedes escribir cualquier modelo de faster-whisper. Usa CPU por defecto; "
            "la GPU requiere CUDA 12 + cuBLAS.",
            style="Muted.TLabel",
            wraplength=380,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))
        ttk.Label(
            settings,
            text="60 fps se ve más fluido; 30 fps renderiza más rápido.",
            style="Muted.TLabel",
            wraplength=380,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

    def _combo(
        self,
        parent,
        label: str,
        values,
        row: int,
        column: int,
        default: str | None = None,
        editable: bool = False,
        width: int = 18,
    ) -> tk.StringVar:
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=column, sticky="w", padx=(0, 12), pady=(0, 8))
        ttk.Label(frame, text=label, style="Muted.TLabel").pack(anchor="w")
        var = tk.StringVar(value=default or str(values[0]))
        ttk.Combobox(
            frame,
            textvariable=var,
            values=[str(value) for value in values],
            width=width,
            state="normal" if editable else "readonly",
        ).pack(anchor="w")
        return var

    # ------------------------------------------------------------ acciones
    def _channel_value(self) -> str:
        return " ".join(self.channel_text.get("1.0", "end").split()).strip()

    def _set_channel(self, value: str) -> None:
        self._syncing = True
        try:
            self.channel_text.delete("1.0", "end")
            self.channel_text.insert("1.0", value)
            self.channel_text.edit_modified(False)
        finally:
            self._syncing = False

    def _on_channel_modified(self, _event=None) -> None:
        if not self.channel_text.edit_modified():
            return
        self.channel_text.edit_modified(False)
        if self._syncing:
            return
        if self._channel_after is not None:
            self.after_cancel(self._channel_after)
        self._channel_after = self.after(600, self._commit_channel)

    def _commit_channel(self) -> None:
        if self._channel_after is not None:
            try:
                self.after_cancel(self._channel_after)
            except Exception:  # noqa: BLE001 - el widget pudo cerrarse
                pass
            self._channel_after = None
        project = self.window.project
        if project is None or self._syncing:
            return
        text = self._channel_value()
        if text == project.channel_prompt:
            return
        had_outputs = bool(
            project.base_pattern
            or project.base_prompt
            or project.prompts
            or project.seo.title
            or project.seo.description
            or project.seo.keywords
        )
        try:
            changed = store.set_channel_prompt(project, text, invalidate=True)
        except AppError as exc:
            messagebox.showerror("No se pudo guardar el prompt del canal", exc.user_message)
            return
        except Exception as exc:  # noqa: BLE001 - guardar puede fallar por permisos
            messagebox.showerror("No se pudo guardar el prompt del canal", str(exc))
            return
        if changed:
            if had_outputs:
                self.window.log.append(
                    "Prompt del canal actualizado: se borraron el patrón base, los "
                    "prompts y el SEO. Pulsa «Rehacer guion con IA» en 3 · Guion para "
                    "aplicarlo también al guion."
                )
            self.window.reload()

    def _plan(self) -> None:
        self._commit_channel()
        audio = Path(self.audio.get())
        output = Path(self.out.get()).expanduser()

        if not audio.is_file():
            messagebox.showerror("Falta el audio", "Elige un archivo de audio válido.")
            return
        if not self.out.get():
            messagebox.showerror("Falta la carpeta", "Elige una carpeta para el proyecto.")
            return

        styles = self.window.reference_page.style_paths()
        minimum, maximum = config.reference_limits()
        if len(styles) < minimum or len(styles) > maximum:
            messagebox.showwarning(
                "Imágenes de referencia",
                f"Necesitas entre {minimum} y {maximum} imágenes de referencia en la "
                f"pestaña 2 · Referencia; llevas {len(styles)}.",
            )
            return

        reference = self.window.reference_page.selected()
        if reference and not Path(reference).expanduser().is_file():
            messagebox.showerror(
                "Referencia no encontrada",
                "La imagen del personaje ya no existe. Elige otra, quítala o "
                "desactiva «Usar personaje fijo» en la pestaña Referencia.",
            )
            return

        output.mkdir(parents=True, exist_ok=True)
        if (output / "project.json").exists():
            if not messagebox.askyesno(
                "Recalcular el plan",
                "Se recalcularán el plan y los prompts.\n"
                "La transcripción se reutiliza si el audio no ha cambiado.\n\n¿Continuar?",
            ):
                return

        width, height = config.ASPECTS[self.aspect.get()]
        project = Project(
            work_dir=output,
            input_path=audio,
            use_character=self.window.reference_page.use_character(),
            video_title=self.video_title.get().strip(),
            channel_prompt=self._channel_value(),
            language=self._language_code(),
            fps=float(self.fps.get()),
            aspect=self.aspect.get(),
            width=width,
            height=height,
            whisper_model=self._whisper_id(),
            zones=default_zones(),
            batch_size=config.BATCH_SIZE,
        )
        try:
            project.input_path = store.import_audio(project, audio)
            store.save(project)
            if reference:
                store.save_reference(project, Path(reference))
            store.save_style_images(project, [Path(path) for path in styles])
        except AppError as exc:
            messagebox.showerror("No se pudo guardar", exc.user_message)
            return
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("No se pudo guardar", str(exc))
            return

        self.window.set_work_dir(output)
        self.window.run(runner.plan, "Transcribiendo y planificando…")

    # ------------------------------------------------------ proyecto / caché
    def _on_folder_picked(self, path: str) -> None:
        """El usuario eligió carpeta: el atajo del audio deja de moverla."""
        self._folder_touched = True
        self._on_folder_commit(path)

    def _on_audio_commit(self, path: str) -> None:
        """Al elegir audio, sugiere su carpeta si el usuario no la ha tocado."""
        if self._syncing or self._folder_touched:
            return
        text = (path or "").strip()
        if not text:
            return
        audio = Path(text).expanduser()
        if not audio.is_file():
            return
        parent = audio.parent
        current = self.out.get().strip()
        if current and _same_path(current, parent):
            return
        self._syncing = True
        try:
            self.out.set(str(parent))
        finally:
            self._syncing = False
        self._on_folder_commit(str(parent))

    def _on_folder_commit(self, path: str) -> None:
        """La carpeta es el proyecto: al elegirla, se carga o se descarga."""
        if self._syncing:
            return
        text = (path or "").strip()
        if not text:
            return
        folder = Path(text).expanduser()
        if self.window.worker.running:
            self.window.log.append(
                "Hay una tarea en curso; espera a que termine para cambiar de carpeta."
            )
            return
        if (folder / "project.json").exists():
            if self.window.work_dir and _same_path(folder, self.window.work_dir):
                return
            self.window.open_project(str(folder))
            return
        if self.window.work_dir and not _same_path(folder, self.window.work_dir):
            self.window.clear_project()
            self.window.log.append(
                f"Carpeta nueva: {folder}. Pulsa «Transcribir y planificar» "
                "para crear el proyecto."
            )

    def snapshot(self) -> dict:
        return {
            "audio": self.audio.get(),
            "work_dir": self.out.get(),
            "title": self.video_title.get(),
            "channel_prompt": self._channel_value(),
            "language": self._language_code(),
            "whisper": self._whisper_id(),
            "fps": self.fps.get(),
            "aspect": self.aspect.get(),
        }

    def restore(self, data: dict) -> None:
        if not data:
            return
        self._syncing = True
        try:
            self.audio.set(str(data.get("audio", "")))
            cached = str(data.get("work_dir", "")) or str(DEFAULT_OUTPUT)
            self.out.set(cached)
            self._folder_touched = False
            self.video_title.set(str(data.get("title", "")))
            self._set_channel(str(data.get("channel_prompt", "")))
            self._set_language(str(data.get("language", "")))
            self._set_whisper(str(data.get("whisper", "")))
            self.fps.set(str(data.get("fps", config.DEFAULT_FPS)))
            self.aspect.set(str(data.get("aspect", config.DEFAULT_ASPECT)))
        finally:
            self._syncing = False

    def apply_project(self, project: Project) -> None:
        self._syncing = True
        try:
            self.audio.set(str(project.input_path))
            self.out.set(str(project.work_dir))
            self.video_title.set(project.video_title)
            self._set_channel(project.channel_prompt)
            self._set_language(project.language)
            self._set_whisper(project.whisper_model)
            self.fps.set(f"{project.fps:g}")
            self.aspect.set(project.aspect)
        finally:
            self._syncing = False

    def _language_code(self) -> str:
        return dict(LANGUAGES).get(self.language.get(), "")

    def _whisper_id(self) -> str:
        return self.whisper.get().split(" · ")[0].strip() or config.DEFAULT_WHISPER_MODEL

    def _set_language(self, code: str) -> None:
        self.language.set(
            next((label for label, value in LANGUAGES if value == code), LANGUAGES[0][0])
        )

    def _set_whisper(self, model: str) -> None:
        if not model:
            model = config.DEFAULT_WHISPER_MODEL
        self.whisper.set(
            next((label for value, label in config.WHISPER_CHOICES if value == model), model)
        )

    # ------------------------------------------------------------- estado
    def set_busy(self, busy: bool) -> None:
        if busy:
            self._commit_channel()
        state = "disabled" if busy else "normal"
        for button in self._buttons:
            button.configure(state=state)
        self.audio.set_enabled(not busy)
        self.out.set_enabled(not busy)
        self.channel_text.configure(state=state)

    def refresh(self) -> None:
        project = self.window.project
        if not project:
            self.status.configure(text="Sin proyecto cargado.")
            return
        if not self._syncing and self._channel_value() != project.channel_prompt:
            self._set_channel(project.channel_prompt)
        self.status.configure(
            text=(
                f"{project.work_dir} · {len(project.slots)} imágenes · "
                f"{len(project.prompts)} prompts"
            )
        )


def _same_path(left, right) -> bool:
    try:
        return os.path.normcase(str(Path(left).expanduser().resolve())) == os.path.normcase(
            str(Path(right).expanduser().resolve())
        )
    except OSError:
        return False
