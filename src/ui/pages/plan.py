"""Paso 3: revisar el guion y la tabla de imágenes."""

from __future__ import annotations

from tkinter import messagebox, ttk

import runner

COLUMNS = ("index", "start", "end", "duration", "kind", "zone", "effect", "text")
HEADINGS = {
    "index": "#",
    "start": "Inicio",
    "end": "Fin",
    "duration": "Duración",
    "kind": "Tipo",
    "zone": "Tramo",
    "effect": "Efecto",
    "text": "Texto del audio",
}
WIDTHS = {
    "index": 36,
    "start": 58,
    "end": 58,
    "duration": 62,
    "kind": 80,
    "zone": 70,
    "effect": 90,
    "text": 380,
}
EFFECT_LABELS = {"zoom_in": "Zoom in", "zoom_out": "Zoom out", "none": "—"}


class PlanPage(ttk.Frame):
    def __init__(self, master, window) -> None:
        super().__init__(master, padding=16, style="Page.TFrame")
        self.window = window
        self._buttons: list[ttk.Button] = []
        self._build()

    def _build(self) -> None:
        ttk.Label(self, text="3 · Guion e imágenes", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self,
            text=(
                "La IA decide qué palabras van juntas en cada imagen y el código mide "
                "su duración exacta en el audio. También elige el efecto de cámara "
                "(Zoom in, Zoom out o quieto). Revisa que cada fila cuente una idea. "
                "Los prompts se generan en la pestaña 4 · Prompts."
            ),
            style="Subtitle.TLabel",
            wraplength=900,
            justify="left",
        ).pack(anchor="w", pady=(2, 10))

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 10))
        again = ttk.Button(
            bar,
            text="Rehacer guion con IA",
            style="Accent.TButton",
            command=self._replan,
        )
        again.pack(side="left")
        self._buttons.append(again)
        ttk.Label(
            bar,
            text=(
                "Reutiliza la transcripción y sus tiempos: solo vuelve a cortar el guion. "
                "Sirve para iterar el criterio sin esperar a Whisper."
            ),
            style="Muted.TLabel",
            wraplength=620,
            justify="left",
        ).pack(side="left", padx=(12, 0))

        card = ttk.LabelFrame(self, text="Plan de imágenes", padding=12)
        card.pack(fill="both", expand=True)

        self.status = ttk.Label(card, text="Todavía no hay plan.", style="Muted.TLabel")
        self.status.pack(side="bottom", anchor="w", pady=(10, 0))

        table = ttk.Frame(card)
        table.pack(side="top", fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=COLUMNS, show="headings", height=10)
        for column in COLUMNS:
            self.tree.heading(column, text=HEADINGS[column])
            self.tree.column(
                column, width=WIDTHS[column], anchor="w", stretch=(column == "text")
            )
        self.tree.tag_configure("odd", foreground="#b45309")
        self.tree.tag_configure("tail", foreground="#6b7280")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        for button in self._buttons:
            button.configure(state=state)

    def _replan(self) -> None:
        if not self.window.work_dir:
            messagebox.showwarning("Sin proyecto", "Crea primero el plan en la pestaña Audio.")
            return
        project = self.window.project
        if project and project.prompts:
            if not messagebox.askyesno(
                "Rehacer el guion",
                "Se volverá a cortar el guion y se borrarán los prompts generados.\n"
                "Las imágenes existentes pueden dejar de coincidir.\n\n¿Continuar?",
            ):
                return
        self.window.run(runner.plan, "Rehaciendo el guion con IA…")

    def refresh(self) -> None:
        self.tree.delete(*self.tree.get_children())
        project = self.window.project
        if not project or not project.slots:
            self.status.configure(text="Todavía no hay plan. Empieza en la pestaña Audio.")
            return

        average = sum(slot.duration for slot in project.slots) / len(project.slots)
        odd = 0
        for slot in project.slots:
            zone = project.zone_for(slot.start)
            outside = (
                not slot.tail
                and (slot.duration < zone.minimum - 0.01 or slot.duration > zone.maximum + 0.01)
            )
            if outside:
                odd += 1
            tags = []
            if outside:
                tags.append("odd")
            elif slot.tail:
                tags.append("tail")
            self.tree.insert(
                "",
                "end",
                values=(
                    slot.index,
                    f"{slot.start:.2f}",
                    f"{slot.end:.2f}",
                    f"{slot.duration:.2f}",
                    slot.kind or "—",
                    slot.zone + (" · cola" if slot.tail else ""),
                    EFFECT_LABELS.get(slot.effect, "—"),
                    " ".join(slot.text.split())[:200],
                ),
                tags=tags,
            )

        source = "IA" if project.plan_source == "ai" else "reparto local"
        detail = f"{len(project.slots)} imágenes · media {average:.2f} s · guion: {source}"
        if odd:
            detail += f" · {odd} fuera de rango (por el texto)"
        self.status.configure(text=detail)
