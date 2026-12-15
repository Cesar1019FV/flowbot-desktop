"""Widgets reutilizables de Tkinter."""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable


class PathRow(ttk.Frame):
    """Etiqueta + campo + botón para elegir archivo o carpeta."""

    def __init__(
        self,
        master,
        label: str,
        *,
        mode: str = "file",
        filetypes: list[tuple[str, str]] | None = None,
        initial: str = "",
        on_commit: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(master)
        self.mode = mode
        self.filetypes = filetypes or [("Todos", "*.*")]
        self.on_commit = on_commit
        ttk.Label(self, text=label, width=9).pack(side="left")
        self.var = tk.StringVar(value=initial)
        self.entry = ttk.Entry(self, textvariable=self.var, width=1)
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.entry.bind("<Return>", self._commit_event)
        self.entry.bind("<FocusOut>", self._commit_event)
        self.button = ttk.Button(self, text="Elegir…", width=9, command=self._browse)
        self.button.pack(side="left")

    def _browse(self) -> None:
        if self.mode == "dir":
            chosen = filedialog.askdirectory(title="Elegir carpeta")
        else:
            chosen = filedialog.askopenfilename(title="Elegir archivo", filetypes=self.filetypes)
        if chosen:
            self.var.set(chosen)
            self._commit()

    def _commit_event(self, _event=None) -> None:
        self._commit()

    def _commit(self) -> None:
        if self.on_commit is not None:
            self.on_commit(self.get())

    def get(self) -> str:
        return self.var.get().strip()

    def set(self, value: str) -> None:
        self.var.set(value)

    def set_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self.entry.configure(state=state)
        self.button.configure(state=state)


class LogPanel(ttk.Frame):
    """Consola de solo lectura con marca de tiempo."""

    def __init__(self, master, height: int = 9) -> None:
        super().__init__(master)
        self.text = tk.Text(
            self,
            height=height,
            wrap="word",
            state="disabled",
            background="#0f172a",
            foreground="#e2e8f0",
            insertbackground="#e2e8f0",
            relief="flat",
            padx=8,
            pady=6,
        )
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def append(self, message: str) -> None:
        self.text.configure(state="normal")
        self.text.insert("end", f"[{datetime.now():%H:%M:%S}] {message}\n")
        self.text.see("end")
        self.text.configure(state="disabled")

    def clear(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")


class ProgressRow(ttk.Frame):
    """Barra de progreso con etiqueta de estado."""

    def __init__(self, master) -> None:
        super().__init__(master)
        self.bar = ttk.Progressbar(self, maximum=100)
        self.bar.pack(side="left", fill="x", expand=True)
        self.label = ttk.Label(self, text="Listo", width=24, anchor="e")
        self.label.pack(side="left", padx=(8, 0))

    def set(self, pct: float, label: str | None = None) -> None:
        self.bar["value"] = max(0.0, min(100.0, float(pct or 0)))
        if label:
            self.label.configure(text=label)

    def reset(self) -> None:
        self.bar["value"] = 0
        self.label.configure(text="Listo")


def open_in_explorer(path: Path) -> None:
    target = Path(path)
    target.mkdir(parents=True, exist_ok=True)
    try:
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
    except Exception as exc:  # noqa: BLE001
        messagebox.showwarning("No se pudo abrir la carpeta", str(exc))
