"""One place for colours, fonts and display scaling."""
import base64
import os
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from .icon import png

BG, CARD, INK, SUB, LINE = "#F5F7F9", "#FFFFFF", "#1F2933", "#5A6672", "#D5DCE3"
ACCENT, ACCENT_DARK, ACCENT_SOFT, ACCENT_LINE = "#1F5E9E", "#174A7E", "#EAF2FA", "#BFD6EC"


class Theme:
    def __init__(self, root):
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        base = tkfont.nametofont("TkDefaultFont")
        if os.name == "nt":
            base.configure(family="Yu Gothic UI", size=10)
        family = base.actual("family")
        for name in ("TkTextFont", "TkMenuFont", "TkHeadingFont"):
            tkfont.nametofont(name).configure(family=family, size=10, weight="normal")
        self.base = base
        self.big = tkfont.Font(root, family=family, size=17, weight="bold")
        self.title = tkfont.Font(root, family=family, size=14, weight="bold")
        self.strong = tkfont.Font(root, family=family, size=11, weight="bold")
        self.large = tkfont.Font(root, family=family, size=12)
        root.configure(background=BG)
        root.option_add("*Menu.font", "TkMenuFont")
        root.option_add("*TCombobox*Listbox.font", "TkDefaultFont")
        self._styles(root)
        self.icons = [tk.PhotoImage(master=root, data=base64.b64encode(png(size))) for size in (self.px(16), self.px(32))]
        root.iconphoto(True, *reversed(self.icons))

    def px(self, value):
        """Logical pixels at 100% to real pixels."""
        return round(value * self.scale)

    def pad(self, *values):
        return tuple(self.px(v) for v in values)

    def _styles(self, root):
        px, style = self.px, ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=INK, font=self.base, bordercolor=LINE, lightcolor=BG, darkcolor=BG, focuscolor=ACCENT)
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("Soft.TFrame", background=ACCENT_SOFT)
        for name, back in (("", BG), ("Card.", CARD), ("Soft.", ACCENT_SOFT)):
            style.configure(name + "TLabel", background=back, foreground=INK)
            style.configure(name + "Hint.TLabel", background=back, foreground=SUB)
            style.configure(name + "Strong.TLabel", background=back, foreground=INK, font=self.strong)
            style.configure(name + "Title.TLabel", background=back, foreground=INK, font=self.title)
            style.configure(name + "Big.TLabel", background=back, foreground=INK, font=self.big)
            style.configure(name + "Large.TLabel", background=back, foreground=SUB, font=self.large)
        style.configure("Step.TLabel", foreground="#8A95A0", font=self.strong)
        style.configure("Active.Step.TLabel", foreground=ACCENT, font=self.strong)
        style.configure("TButton", padding=self.pad(13, 6), background=CARD, lightcolor=CARD, darkcolor=CARD, bordercolor="#BCC6D0", relief="raised", borderwidth=1)
        style.map("TButton", background=[("disabled", BG), ("pressed", "#E3E9EF"), ("active", "#EEF2F6")], foreground=[("disabled", "#9AA4AE")],
                  bordercolor=[("disabled", LINE), ("focus", ACCENT)], lightcolor=[("active", "#EEF2F6")], darkcolor=[("active", "#EEF2F6")])
        style.configure("Primary.TButton", background=ACCENT, foreground="white", lightcolor=ACCENT, darkcolor=ACCENT, bordercolor=ACCENT, focuscolor="white", font=self.strong)
        style.map("Primary.TButton", background=[("disabled", "#C9D3DD"), ("pressed", ACCENT_DARK), ("active", ACCENT_DARK)], foreground=[("disabled", "white")],
                  bordercolor=[("disabled", "#C9D3DD"), ("focus", INK)], lightcolor=[("disabled", "#C9D3DD"), ("active", ACCENT_DARK)], darkcolor=[("disabled", "#C9D3DD"), ("active", ACCENT_DARK)])
        style.configure("Huge.Primary.TButton", padding=self.pad(34, 11), font=self.title)
        for name, back in (("Quiet.TButton", BG), ("Card.Quiet.TButton", CARD), ("Soft.Quiet.TButton", ACCENT_SOFT)):
            style.configure(name, background=back, foreground=ACCENT, lightcolor=back, darkcolor=back, bordercolor=back, padding=self.pad(8, 5))
            style.map(name, background=[("active", "#E4EBF2")], lightcolor=[("active", "#E4EBF2")], darkcolor=[("active", "#E4EBF2")], bordercolor=[("focus", ACCENT)], foreground=[("disabled", "#9AA4AE")])
        style.configure("TMenubutton", background=BG, width=0, padding=self.pad(8, 5), arrowsize=px(5), relief="flat", bordercolor=BG)
        style.map("TMenubutton", background=[("active", "#E4EBF2")])
        style.configure("Treeview", rowheight=self.base.metrics("linespace") + px(11), background=CARD, fieldbackground=CARD, bordercolor=LINE, lightcolor=LINE, borderwidth=0)
        style.configure("Treeview.Cell", padding=self.pad(8, 0))
        style.map("Treeview", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)], background=[("selected", "#D6E6F6")], foreground=[("selected", INK)])
        style.configure("Treeview.Heading", font=self.base, background="#EDF1F5", foreground=INK, relief="flat", padding=self.pad(8, 6), bordercolor=LINE, lightcolor="#EDF1F5", darkcolor=LINE)
        style.map("Treeview.Heading", background=[("active", "#DDE6EF")])
        for name in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
            style.configure(name, background="#C6CFD8", troughcolor="#EDF1F5", bordercolor="#EDF1F5", lightcolor="#C6CFD8", darkcolor="#C6CFD8", arrowcolor=SUB, gripcount=0, arrowsize=px(12), width=px(13))
            style.map(name, background=[("disabled", "#EDF1F5")], lightcolor=[("disabled", "#EDF1F5")], darkcolor=[("disabled", "#EDF1F5")])
        for name in ("TCombobox", "TSpinbox", "TEntry"):
            style.configure(name, fieldbackground=CARD, background=CARD, padding=self.pad(6, 4), arrowsize=px(12), bordercolor="#BCC6D0", lightcolor=CARD, darkcolor=CARD)
            style.map(name, fieldbackground=[("disabled", BG), ("readonly", CARD)], bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
                      selectbackground=[("readonly", CARD)], selectforeground=[("readonly", INK)])
        style.configure("TNotebook", background=BG, bordercolor=LINE)
        style.configure("TNotebook.Tab", padding=self.pad(12, 5), background="#E6EBF0", bordercolor=LINE, lightcolor="#E6EBF0")
        style.map("TNotebook.Tab", background=[("selected", CARD)], lightcolor=[("selected", CARD)])
        style.configure("TProgressbar", background=ACCENT, troughcolor="#DDE4EB", bordercolor="#DDE4EB", lightcolor=ACCENT, darkcolor=ACCENT, thickness=px(5))
        self._checks(root, style)

    def _checks(self, root, style):
        """The stock indicator is a cross, which reads as 'no'. Draw a tick at the current scale."""
        size = self.px(16)

        def draw(checked, enabled=True):
            image = tk.PhotoImage(master=root, width=size, height=size)
            edge, fill = ("#8996A3" if enabled else LINE), CARD
            if checked:
                edge = fill = ACCENT if enabled else "#AAB9C8"
            rows = []
            for y in range(size):
                row = []
                for x in range(size):
                    u, v = (x + .5) / size, (y + .5) / size
                    border = min(x, y, size - 1 - x, size - 1 - y) < max(1, size // 16)
                    # Distance to the two strokes of the tick.
                    d = min(_distance(u, v, .24, .52, .43, .71), _distance(u, v, .43, .71, .77, .32))
                    row.append("#FFFFFF" if checked and d < .075 else edge if border else fill)
                rows.append("{" + " ".join(row) + "}")
            image.put(" ".join(rows))
            return image

        self.images = [draw(False), draw(True), draw(False, False), draw(True, False)]
        off, on, off_disabled, on_disabled = self.images
        style.element_create("Tick.indicator", "image", off, ("disabled", "selected", on_disabled), ("disabled", off_disabled), ("selected", on), border=0, sticky="w", width=size + self.px(6))
        style.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("Tick.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [("Checkbutton.label", {"sticky": "nswe"})]})]})])
        for name, back in (("TCheckbutton", BG), ("Card.TCheckbutton", CARD)):
            style.configure(name, background=back, padding=self.pad(2, 3))
            style.map(name, background=[("active", back)], foreground=[("disabled", "#9AA4AE")])
        style.layout("Card.TCheckbutton", style.layout("TCheckbutton"))


def _distance(x, y, ax, ay, bx, by):
    t = max(0, min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)))
    return ((x - ax - t * (bx - ax)) ** 2 + (y - ay - t * (by - ay)) ** 2) ** .5
