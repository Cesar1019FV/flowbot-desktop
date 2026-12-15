"""Punto de entrada: python app.py"""

from __future__ import annotations

import sys
import tkinter as tk

import config


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    config.load_env()

    if "--check" in sys.argv:
        import checks

        for check in checks.run_checks():
            mark = "AVISO" if check.warning else ("OK" if check.ok else "FALLO")
            print(f"[{mark}] {check.name}: {check.detail}")
        return 0

    try:
        from ui.window import MainWindow
    except ImportError as exc:
        print(f"Falta una dependencia: {exc}")
        print("Ejecuta:  pip install -r requirements.txt")
        return 1

    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass

    config.ensure_dirs()
    root = tk.Tk()
    root.title(config.APP_TITLE)
    MainWindow(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
