"""Starts the Weather app. (Double-click 'Start Weather.bat' instead.)"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    from weather.ui import main
    main(HERE)
except Exception:  # show startup problems instead of failing silently
    log = os.path.join(HERE, "data", "error_log.txt")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "a", encoding="utf8") as f:
        f.write(traceback.format_exc() + "\n")
    try:
        from tkinter import messagebox
        messagebox.showerror("Weather", "The app hit a problem starting up.\n\n"
                             f"Details were saved to:\n{log}")
    except Exception:  # noqa: BLE001
        pass
    raise
