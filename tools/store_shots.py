"""Screens for the Microsoft Store listing, made from the built-in invented table only.

Usage: python tools/store_shots.py OUTDIR
The Store asks for at least 1366x768. The screens are drawn at 150% and show what the installed app shows,
so an evaluation build is refused.
"""
import sys
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.ui_shots import capture, clipped  # noqa: E402

MINIMUM = (1366, 768)


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    from sheet_forge import gui
    from sheet_forge.version import EVALUATION
    if EVALUATION:
        raise SystemExit("The Store shows the stable version only")
    from sheet_forge.dpi import configure_dpi
    configure_dpi()
    bad = []
    with patch.object(gui, "packaged", lambda: True):
        root = tk.Tk()
        root.tk.call("tk", "scaling", 144 / 72)
        app = gui.StudioApp(root)
        app.hide_reminder = True

        def shot(name):
            for _ in range(12):
                root.update()
                time.sleep(0.02)
            size = capture(root, out / f"{name}.png", frame=False)
            cut = clipped(root)
            print(f"{name}: {size[0]}x{size[1]} clipped={cut}")
            if cut or size[0] < MINIMUM[0] or size[1] < MINIMUM[1]:
                bad.append(name)

        shot("1-paste")
        app.try_sample()
        shot("2-question")
        app.skip_questions()
        shot("3-result")
        app.open_detail()
        shot("4-settings")
        root.destroy()
    return bad


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    failed = main(Path(sys.argv[1]))
    if failed:
        raise SystemExit("Not usable: " + ", ".join(failed))
