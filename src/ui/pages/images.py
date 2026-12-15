"""Paso 5: proveedor de IA y generación en Flow."""

from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import config
import runner
from plan import store
from ui.widgets import open_in_explorer

PROVIDERS = (("Compatible con OpenAI", "openai"),)

ENV_HELP = (
    f".env junto a start.bat:  {config.LLM_BASE_URL_ENV} · {config.LLM_API_KEY_ENV} · {config.LLM_MODEL_ENV}\n"
    f"Ejemplo: {config.LLM_BASE_URL_ENV}={config.LLM_BASE_URL} · "
    f"{config.LLM_API_KEY_ENV}=tu-clave · {config.LLM_MODEL_ENV}={config.LLM_MODEL}\n"
    "Si rellenas los campos de arriba, también se guardan en settings.json."
)


class ImagesPage(ttk.Frame):
    def __init__(self, master, window) -> None:
        super().__init__(master, padding=16, style="Page.TFrame")
        self.window = window
        self._buttons: list[ttk.Button] = []
        self._build()
        self._load_settings()

    # ------------------------------------------------------------- layout
    def _build(self) -> None:
        ttk.Label(self, text="5 · Imágenes", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self,
            text=(
                "Cada imagen recibe un prompt escrito en inglés y un lote de 20. "
                "Puedes pegarlos a mano en Flow o dejar que el navegador lo haga."
            ),
            style="Subtitle.TLabel",
            wraplength=900,
            justify="left",
        ).pack(anchor="w", pady=(2, 12))

        provider_card = ttk.LabelFrame(
            self, text="Proveedor de IA (cualquier API compatible con OpenAI)", padding=10
        )
        provider_card.pack(fill="x")

        grid = ttk.Frame(provider_card)
        grid.pack(fill="x")
        self.provider = self._combo(
            grid, "Proveedor", [label for label, _ in PROVIDERS], 0, 0, width=28
        )
        self.model = self._entry(grid, "Modelo", config.LLM_MODEL, 0, 1, width=32)
        self.base_url = self._entry(
            grid, "Base URL", config.LLM_BASE_URL, 1, 0, width=62, columnspan=2
        )
        self.key = self._entry(grid, "API key", "", 2, 0, width=44, show="*")
        self.batch = self._entry(
            grid, "Imágenes por bloque (20 fijo)", str(config.BATCH_SIZE), 2, 1, width=8
        )
        self.batch.configure(state="readonly")
        self.style = self._entry(
            grid, "Estilo fijo (opcional)", "", 3, 0, width=62, columnspan=2
        )

        ttk.Label(
            provider_card,
            text=ENV_HELP,
            style="Muted.TLabel",
            justify="left",
            font=("Consolas", 9),
        ).pack(anchor="w", pady=(8, 6))

        test = ttk.Button(
            provider_card, text="Probar conexión", style="Ghost.TButton", command=self._test
        )
        test.pack(anchor="w")
        self._buttons.append(test)

        actions = ttk.LabelFrame(self, text="Generar imágenes", padding=10)
        actions.pack(fill="x", pady=(10, 0))
        ttk.Label(
            actions,
            text=(
                "Los prompts se generan en la pestaña 4 · Prompts. Si una imagen ya "
                "existe en la carpeta del proyecto, no se vuelve a generar (no gasta créditos)."
            ),
            style="Muted.TLabel",
            wraplength=880,
            justify="left",
        ).pack(anchor="w")

        bar = ttk.Frame(actions)
        bar.pack(fill="x", pady=(8, 0))
        flow = ttk.Button(
            bar, text="Generar en Flow", style="Accent.TButton", command=self._flow
        )
        flow.pack(side="left", padx=(0, 8))
        folder = ttk.Button(
            bar, text="Abrir carpeta", style="Ghost.TButton", command=self._open_folder
        )
        folder.pack(side="left")
        self._buttons.extend([flow, folder])

        self.status = ttk.Label(self, text="Sin proyecto.", style="Subtitle.TLabel")
        self.status.pack(anchor="w", pady=(10, 0))
        ttk.Label(
            self,
            text="Aviso: cada imagen consume créditos de tu cuenta de Google Flow.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(2, 0))

    def _combo(self, parent, label: str, values, row: int, column: int, width: int = 20) -> tk.StringVar:
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=column, sticky="w", padx=(0, 12), pady=(0, 6))
        ttk.Label(frame, text=label, style="Muted.TLabel").pack(anchor="w")
        var = tk.StringVar(value=str(values[0]))
        ttk.Combobox(
            frame,
            textvariable=var,
            values=[str(value) for value in values],
            width=width,
            state="readonly",
        ).pack(anchor="w")
        return var

    def _entry(
        self,
        parent,
        label: str,
        default: str,
        row: int,
        column: int,
        width: int = 32,
        show: str = "",
        columnspan: int = 1,
    ) -> ttk.Entry:
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=column, columnspan=columnspan, sticky="we", padx=(0, 12), pady=(0, 6))
        ttk.Label(frame, text=label, style="Muted.TLabel").pack(anchor="w")
        entry = ttk.Entry(frame, width=width, show=show)
        entry.insert(0, default)
        entry.pack(anchor="w", fill="x")
        return entry

    # ------------------------------------------------------------ ajustes
    def _load_settings(self) -> None:
        settings = config.load_settings()
        base = (
            os.environ.get(config.LLM_BASE_URL_ENV)
            or settings.get("llm_base_url")
            or config.LLM_BASE_URL
        )
        model = (
            os.environ.get(config.LLM_MODEL_ENV)
            or settings.get("llm_model")
            or config.LLM_MODEL
        )
        key = os.environ.get(config.LLM_API_KEY_ENV) or settings.get("llm_api_key") or ""

        self._set(self.base_url, str(base))
        self._set(self.model, str(model))
        if key:
            self._set(self.key, str(key))

    def _save_settings(self) -> None:
        self.persist_settings()

    def persist_settings(self) -> None:
        settings = config.load_settings()
        settings["llm_base_url"] = self.base_url.get().strip()
        settings["llm_model"] = self.model.get().strip()
        key = self.key.get().strip()
        if key:
            settings["llm_api_key"] = key
        config.save_settings(settings)

    @staticmethod
    def _set(entry: ttk.Entry, value: str) -> None:
        state = str(entry.cget("state"))
        if state == "readonly":
            entry.configure(state="normal")
        entry.delete(0, "end")
        entry.insert(0, value)
        if state == "readonly":
            entry.configure(state="readonly")

    # ------------------------------------------------------------ acciones
    def _prepare(self) -> bool:
        project = self.window.project
        if not project:
            messagebox.showwarning("Sin proyecto", "Crea primero el plan en la pestaña Audio.")
            return False

        folder = self.window.input_page.out.get().strip()
        if folder and self.window.work_dir and not _same_path(Path(folder), self.window.work_dir):
            messagebox.showwarning(
                "Carpeta distinta",
                "La carpeta escrita no es el proyecto cargado.\n"
                "Pulsa «Transcribir y planificar» o elige la carpeta del proyecto.",
            )
            return False

        self._save_settings()
        project.provider = "openai"
        project.llm_model = self.model.get().strip()
        style = self.style.get().strip()
        if style == config.LEGACY_FALLBACK_STYLE:
            style = ""
            self._set(self.style, "")
        project.style = style
        project.batch_size = config.BATCH_SIZE

        store.save(project)
        return True

    def prepare_project(self) -> bool:
        """Guarda proveedor, modelo, estilo y lote; lo reutiliza la pestaña Prompts."""
        return self._prepare()

    def _test(self) -> None:
        self._save_settings()
        self.window.run_task(runner.test_llm, None, "Probando el proveedor de IA…")

    def _flow(self) -> None:
        if not self._prepare():
            return
        project = self.window.project
        if not project.prompts:
            messagebox.showwarning(
                "Sin prompts", "Genera primero los prompts en la pestaña 4 · Prompts."
            )
            return
        missing = store.missing_slots(project)
        if not missing:
            messagebox.showinfo("Sin pendientes", "Todas las imágenes ya existen.")
            return
        if not messagebox.askyesno(
            "Generar en Flow",
            f"Se generarán {len(missing)} imágenes.\n"
            "Consume créditos de tu cuenta de Google Flow.\n\n¿Continuar?",
        ):
            return
        self.window.run(runner.images_flow, "Generando imágenes en Flow…")

    def _open_folder(self) -> None:
        project = self.window.project
        if not project:
            messagebox.showwarning("Sin proyecto", "Crea primero el plan.")
            return
        open_in_explorer(project.images_dir)

    # ------------------------------------------------------------- estado
    def snapshot(self) -> dict:
        return {
            "provider": "openai",
            "batch": str(config.BATCH_SIZE),
            "style": self.style.get().strip(),
        }

    def llm_values(self) -> dict:
        return {
            "base_url": self.base_url.get().strip(),
            "model": self.model.get().strip(),
            "key": self.key.get().strip(),
        }

    def restore(self, data: dict) -> None:
        if not data:
            return
        code = str(data.get("provider", "openai"))
        self.provider.set(
            next((label for label, value in PROVIDERS if value == code), PROVIDERS[0][0])
        )
        self._set(self.batch, str(config.BATCH_SIZE))
        self._set(self.style, str(data.get("style") or self.style.get()))

    def apply_project(self, project) -> None:
        labels = {code: label for label, code in PROVIDERS}
        self.provider.set(labels.get(project.provider, PROVIDERS[0][0]))
        if project.llm_model:
            self._set(self.model, project.llm_model)
        self._set(self.batch, str(config.BATCH_SIZE))
        style = project.style.strip()
        if style == config.LEGACY_FALLBACK_STYLE:
            project.style = ""
            style = ""
        self._set(self.style, style)

    def set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        for button in self._buttons:
            button.configure(state=state)

    def refresh(self) -> None:
        project = self.window.project
        if not project:
            self.status.configure(text="Sin proyecto.")
            return

        existing = sum(1 for slot in project.slots if store.image_exists(project, slot))
        self.status.configure(
            text=f"Imágenes: {existing}/{len(project.slots)} · prompts: {len(project.prompts)}"
        )


def _same_path(left: Path, right: Path) -> bool:
    try:
        return os.path.normcase(str(Path(left).expanduser().resolve())) == os.path.normcase(
            str(Path(right).expanduser().resolve())
        )
    except OSError:
        return False
