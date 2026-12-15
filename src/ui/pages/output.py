"""Paso 6: ZIP, vídeo explícito y bloque SEO."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import runner
from plan import store


class OutputPage(ttk.Frame):
    def __init__(self, master, window) -> None:
        super().__init__(master, padding=16, style="Page.TFrame")
        self.window = window
        self._buttons: list[ttk.Button] = []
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
                "Vídeo: una sola pasada con los frames exactos del guion y el audio. "
                "La barra de progreso y el registro muestran el avance."
            ),
            style="Muted.TLabel",
            wraplength=880,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))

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
            height=10,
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
        if not messagebox.askyesno(
            "Obtener vídeo con audio",
            "El render puede tardar varios minutos y usa CPU.\n¿Empezar ahora?",
        ):
            return
        self.window.run(runner.render_video, "Renderizando vídeo con audio…")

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
        self.status.configure(
            text=(
                f"{len(project.slots)} imágenes · ZIP: {zip_state} · "
                f"vídeo: {video_state} · SEO: {'sí' if seo.title else 'no'}"
            )
        )

    def _set_text(self, content: str) -> None:
        self.seo_text.configure(state="normal")
        self.seo_text.delete("1.0", "end")
        self.seo_text.insert("1.0", content)
        self.seo_text.configure(state="disabled")
