"""Shared window behaviour: work off the UI thread, dialogs that behave alike, and visible failures."""
import gc
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import ttk, messagebox
from .theme import ACCENT_LINE, CARD, INK


class Desktop:
    """Mixin for StudioApp. Expects root, theme and workspace."""

    working = False
    closing = False

    def install(self):
        # Enter activates the focused button; Tk only offers Space.
        self.root.bind_class("TButton", "<Return>", lambda e: e.widget.invoke())
        self.root.report_callback_exception = self.unexpected

    def unexpected(self, kind, error, trace):
        """Tell the user instead of failing silently. Location only: messages may quote source text."""
        last = traceback.extract_tb(trace)[-1] if trace else None
        where = f"{Path(last.filename).stem}:{last.lineno}" if last else ""
        messagebox.showerror("問題が起きました", f"操作を完了できませんでした。もう一度お試しください。続く場合は、次の番号をお知らせください。\n\n{kind.__name__} {where}")

    def work(self, text, call):
        """Run ``call`` on a worker thread and return its result. Input is blocked, the window stays alive."""
        if self.working:
            raise RuntimeError("Already working")
        self.working = True
        done, result = tk.BooleanVar(self.root, False), []

        def job():
            try:
                result.append((True, call()))
            except BaseException as exc:
                result.append((False, exc))

        # Tk objects must not be finalised on the worker, so no cyclic collection while it runs.
        collecting = gc.isenabled()
        gc.collect()
        gc.disable()
        thread = threading.Thread(target=job, daemon=True)
        cover = ttk.Frame(self.root)
        # An invisible widget takes the grab at once, so a second click cannot start anything.
        cover.place(x=0, y=0, width=1, height=1)
        focus = self.root.focus_get()

        def show():
            if done.get():
                return
            cover.place(in_=self.workspace, x=0, y=0, relwidth=1, relheight=1, width=0, height=0)
            cover.lift()
            box = ttk.Frame(cover)
            box.place(relx=.5, rely=.42, anchor="center")
            ttk.Label(box, text=text, style="Strong.TLabel").pack(pady=(0, self.theme.px(12)))
            bar = ttk.Progressbar(box, mode="indeterminate", length=self.theme.px(260))
            bar.pack()
            bar.start(15)

        def poll():
            if thread.is_alive():
                self.root.after(15, poll)
            else:
                done.set(True)

        try:
            cover.update_idletasks()
            cover.grab_set()
        except tk.TclError:
            pass  # Hidden window (self test).
        timer = self.root.after(250, show)
        thread.start()
        poll()
        try:
            if not done.get():  # A quick job may have finished inside the first poll.
                self.root.wait_variable(done)
        finally:
            self.working = False
            if collecting:
                gc.enable()
            self.root.after_cancel(timer)
            cover.destroy()
        if self.closing:
            self.root.after_idle(self.root.destroy)
        elif focus is not None and focus.winfo_exists():
            focus.focus_set()
        ok, value = result[0]
        if not ok:
            raise value
        return value

    def close(self):
        if self.working:
            self.closing = True
        elif not self.update_busy:
            self.root.destroy()

    # --- dialogs ---------------------------------------------------------------------
    def _dialog(self, title, parent=None):
        d = tk.Toplevel(self.root)
        d.withdraw()
        d.title(title)
        d.configure(background=ttk.Style(self.root).lookup("TFrame", "background"))
        d.transient(parent or self.root)
        d.resizable(False, False)
        d.bind("<Escape>", lambda e: d.destroy())
        return d

    def _show(self, d, focus=None):
        d.update_idletasks()
        w, h = d.winfo_reqwidth(), d.winfo_reqheight()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 3
        x = max(0, min(x, self.root.winfo_screenwidth() - w))
        y = max(0, min(y, self.root.winfo_screenheight() - h - self.theme.px(60)))
        d.geometry(f"+{x}+{y}")
        if self.root.winfo_viewable():
            d.deiconify()
            d.wait_visibility()
            d.grab_set()
            (focus or d).focus_set()
        d.wait_window()

    def card(self, parent, pad=(16, 12), line=ACCENT_LINE, back=CARD):
        return tk.Frame(parent, background=back, highlightbackground=line, highlightcolor=line, highlightthickness=max(1, self.theme.px(1)),
                        padx=self.theme.px(pad[0]), pady=self.theme.px(pad[1]))

    def wrapping(self, label, margin=0):
        """Keep a label's wrap width equal to the room it is given."""
        px = self.theme.px
        label.master.bind("<Configure>", lambda e: label.configure(wraplength=max(px(200), e.width - px(margin))), add="+")
        return label


def table(parent, theme, **options):
    """A Treeview with a vertical scrollbar, and a horizontal one when needed."""
    area = ttk.Frame(parent)
    view = ttk.Treeview(area, show="headings", **options)
    bars = {}
    for orient, where in (("vertical", dict(row=0, column=1, sticky="ns")), ("horizontal", dict(row=1, column=0, sticky="ew"))):
        bar = ttk.Scrollbar(area, orient=orient, command=view.yview if orient == "vertical" else view.xview)
        bar.grid(**where)
        bars[orient] = bar

    def across(first, last):
        bar = bars["horizontal"]
        bar.set(first, last)
        needed = float(first) > 0 or float(last) < 1
        if needed != bool(bar.winfo_manager()):  # Repeating grid() would schedule this callback again.
            (bar.grid if needed else bar.grid_remove)()

    # Only one bar may come and go: hiding both makes each change the other's room, without end.
    view.configure(yscrollcommand=bars["vertical"].set, xscrollcommand=across)
    view.grid(row=0, column=0, sticky="nsew")
    area.rowconfigure(0, weight=1)
    area.columnconfigure(0, weight=1)
    return area, view


__all__ = ["Desktop", "table", "INK"]
