"""Capture the real Tk screens on Windows, using synthetic input only.

Usage: python tools/ui_shots.py OUTDIR [--dpi 96] [--screen 1920x1080] [--only NAME]
DPI other than the current display is a simulation (Tk scaling override).
No third-party packages: PrintWindow plus a minimal PNG writer.
"""
import argparse
import ctypes
import struct
import sys
import tempfile
import time
import tkinter as tk
import zlib
from ctypes import wintypes
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def png(path, width, height, bgra):
    rows = bytearray()
    for y in range(height):
        line = bgra[y * width * 4:(y + 1) * width * 4]
        rgb = bytearray(width * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = line[2::4], line[1::4], line[0::4]
        rows += b"\0" + rgb

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


def capture(window, path, frame=True):
    """Save the window. Without the frame the invisible resize border, drawn black, is cut off."""
    window.update_idletasks()
    window.update()
    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    for name in ("GetWindowDC", "GetAncestor"):
        getattr(user, name).restype = ctypes.c_void_p
    for name in ("CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject"):
        getattr(gdi, name).restype = ctypes.c_void_p
    hwnd = ctypes.c_void_p(user.GetAncestor(ctypes.c_void_p(window.winfo_id()), 2))
    rect = wintypes.RECT()
    user.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    dc = ctypes.c_void_p(user.GetWindowDC(hwnd))
    mem = ctypes.c_void_p(gdi.CreateCompatibleDC(dc))
    bmp = ctypes.c_void_p(gdi.CreateCompatibleBitmap(dc, w, h))
    old = ctypes.c_void_p(gdi.SelectObject(mem, bmp))
    try:
        user.PrintWindow(hwnd, mem, 2)
        info = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        data = ctypes.create_string_buffer(w * h * 4)
        gdi.GetDIBits(mem, bmp, 0, h, data, info, 0)
        pixels = data.raw
        if not frame:
            seen = wintypes.RECT()
            ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(hwnd, 9, ctypes.byref(seen), ctypes.sizeof(seen))  # DWMWA_EXTENDED_FRAME_BOUNDS
            x, y, right, bottom = seen.left - rect.left + 1, seen.top - rect.top, seen.right - rect.left - 1, seen.bottom - rect.top - 1  # One more pixel is the border.
            pixels = b"".join(pixels[(row * w + x) * 4:(row * w + right) * 4] for row in range(y, bottom))
            w, h = right - x, bottom - y
        png(path, w, h, pixels)
        return w, h
    finally:
        gdi.SelectObject(mem, old)
        gdi.DeleteObject(bmp)
        gdi.DeleteDC(mem)
        user.ReleaseDC(hwnd, dc)


def clipped(window):
    """Names of mapped widgets that are smaller than they ask for or fall outside the window."""
    found = []
    right, bottom = window.winfo_rootx() + window.winfo_width(), window.winfo_rooty() + window.winfo_height()

    def walk(widget):
        for child in widget.winfo_children():
            if child.winfo_class() in ("Toplevel", "Menu") or not child.winfo_ismapped():
                continue
            if child.winfo_class() in ("TButton", "TLabel", "Label", "TCheckbutton", "TCombobox", "TEntry", "TSpinbox"):
                short = child.winfo_width() < child.winfo_reqwidth() - 2 or child.winfo_height() < child.winfo_reqheight() - 2
                outside = child.winfo_rootx() + child.winfo_width() > right + 1 or child.winfo_rooty() + child.winfo_height() > bottom + 1
                if short or outside:
                    try:
                        text = str(child.cget("text"))[:24]
                    except tk.TclError:
                        text = ""
                    found.append(f"{child.winfo_class()}:{text}")
            walk(child)

    walk(window)
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--dpi", type=int)
    parser.add_argument("--screen")
    parser.add_argument("--only")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    from sheet_forge.dpi import configure_dpi
    from openpyxl import Workbook
    from sheet_forge.fixture import create
    from sheet_forge.gui import StudioApp

    configure_dpi()
    root = tk.Tk()
    actual = root.winfo_fpixels("1i")
    if args.dpi:
        root.tk.call("tk", "scaling", args.dpi / 72)
    if args.screen:
        sw, sh = map(int, args.screen.split("x"))
        tk.Misc.winfo_screenwidth = lambda self: sw
        tk.Misc.winfo_screenheight = lambda self: sh
    print(f"display dpi={actual:.0f} used={root.winfo_fpixels('1i'):.0f} screen={root.winfo_screenwidth()}x{root.winfo_screenheight()}")

    def shot(window, name):
        if args.only and args.only != name:
            return
        # Tk paints on idle; give the first exposure time or the capture is black.
        for _ in range(12):
            window.update()
            time.sleep(0.02)
        bad = clipped(window)
        capture(window, args.out / f"{name}.png")
        print(f"{name}: {window.winfo_width()}x{window.winfo_height()} clipped={bad}")

    def dialog(name, call):
        def wait(self, window=None):
            target = window or self
            shot(target, name)
            target.destroy()
        with patch.object(tk.Misc, "wait_window", wait):
            call()

    errors = []
    with tempfile.TemporaryDirectory() as folder, \
            patch("tkinter.messagebox.showerror", side_effect=lambda *a, **k: errors.append(a)), \
            patch("tkinter.messagebox.showinfo", side_effect=lambda *a, **k: errors.append(a)), \
            patch("tkinter.messagebox.askyesno", return_value=True):
        source = Path(folder) / "synthetic.xlsx"
        create(source)
        app = StudioApp(root)
        app.hide_reminder = True
        shot(root, "1-input")
        app.try_sample()
        shot(root, "2-result-question")
        app.skip_questions()
        shot(root, "3-result")
        app.open_project(source)
        shot(root, "4-result-two-tables")
        app.open_detail()
        shot(root, "5-detail")
        dialog("5b-options", app.toggle_layout)
        dialog("5c-column", app.toggle_rules)
        dialog("5d-range", app.edit_layout)
        app.leave_detail()
        dialog("6-sharing", lambda: app._sharing_dialog(True))
        blocked = Path(folder) / "blocked.xlsx"
        w = Workbook()
        w.active.append(["合否判定", "番号"])
        w.active.append(["Synthetic", 1])
        w.save(blocked)
        app.open_project(blocked)
        shot(root, "7-blocked")
    root.destroy()
    for item in errors:
        print("dialog error:", item)


if __name__ == "__main__":
    main()
