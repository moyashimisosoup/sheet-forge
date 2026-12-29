"""The optional settings screen. Nothing here is needed for an ordinary table."""
import tkinter as tk
from dataclasses import replace
from tkinter import ttk, messagebox
from openpyxl.utils import get_column_letter
from .desktop import table
from .messages import explain
from .plan import KIND_NAMES, default_rules, keep_formula, kind_name, options_for, short
from .privacy import notices, protected_kind, risks
from .studio import Rule, load_project, scan_layouts

EDIT_HINT = "列をダブルクリックしても変更できます。"
PLANNED = ("name", "kana", "address", "derived")
REVERSE = {v: k for k, v in KIND_NAMES.items()}
ROLES = {"row": "行の順番でそろえる", "primary": "主キー", "foreign": "参照キー"}
MODES = {"標準": "項目名と並びを残し、中身を架空のデータに入れ替えます。",
         "機密構造保護": "項目名・位置・書式・件数も一般化し、各表10行の簡単な表にします。列ごとの設定は使いません。",
         "カスタム": "列ごとに、元の値を残すこともできます。共有する前に確認が必要です。"}


def region_name(r):
    return f"{r.label}（{get_column_letter(r.left)}{r.top}:{get_column_letter(r.right)}{r.bottom}）"


class DetailSettings:
    """Mixin for StudioApp. Changes rules only; the result is rebuilt when the user goes back."""

    def build_detail(self, page):
        px, pad = self.theme.px, self.theme.pad
        self.dirty = False
        self.mode = tk.StringVar(value="標準")
        self.mode_hint = tk.StringVar(value=MODES["標準"])
        self.palette = tk.BooleanVar(value=False)
        self.coordinates = tk.BooleanVar(value=True)
        self.range_var, self.depth_var, self.region_count = tk.StringVar(), tk.StringVar(value="1"), tk.StringVar()
        self.keep_sheet, self.default_headers, self.show_source = tk.BooleanVar(), tk.BooleanVar(value=True), tk.BooleanVar()
        self.kind, self.pattern, self.link = tk.StringVar(value=KIND_NAMES["text"]), tk.StringVar(), tk.StringVar()
        self.keep, self.category_count = tk.BooleanVar(), tk.StringVar(value="3")
        self.role, self.parameters, self.blank_every = tk.StringVar(value=ROLES["row"]), tk.StringVar(), tk.StringVar(value="0")

        top = ttk.Frame(page)
        top.pack(fill="x", pady=pad(0, 10))
        self.back_btn = ttk.Button(top, text="結果に戻る", style="Primary.TButton", command=self.leave_detail)
        self.back_btn.pack(side="right")
        ttk.Label(top, text="細かい設定", style="Title.TLabel").pack(anchor="w")
        ttk.Label(top, text="ふだんは変更しなくて大丈夫です。気になるところだけ直せます。", style="Hint.TLabel").pack(anchor="w")
        body = ttk.Frame(page)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y", padx=pad(0, 14))
        ttk.Label(left, text="表").pack(anchor="w")
        buttons = ttk.Frame(left)
        buttons.pack(side="bottom", fill="x")
        self.edit_layout_btn = ttk.Button(buttons, text="表の範囲…", command=self.edit_layout)
        self.edit_layout_btn.pack(fill="x", pady=pad(6, 0))
        ttk.Button(buttons, text="行数・配置・書式…", command=self.toggle_layout).pack(fill="x", pady=pad(6, 0))
        self.notice_count = tk.StringVar(value="元の表の情報")
        ttk.Button(buttons, textvariable=self.notice_count, command=self.show_notices).pack(fill="x", pady=pad(6, 0))
        self.sheets = tk.Listbox(left, exportselection=False, height=4, width=24, font="TkDefaultFont", relief="flat", borderwidth=px(7), activestyle="none",
                                 selectbackground="#D6E6F6", selectforeground="#1F2933", highlightthickness=px(1), highlightbackground="#D5DCE3")
        self.sheets.pack(fill="both", expand=True, pady=pad(4, 0))
        self.sheets.bind("<<ListboxSelect>>", self.choose_sheet)
        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True)
        modes = ttk.Frame(right)
        modes.pack(fill="x")
        ttk.Label(modes, text="作り方").pack(side="left", padx=pad(0, 6))
        self.mode_select = ttk.Combobox(modes, textvariable=self.mode, state="readonly", values=tuple(MODES), width=14)
        self.mode_select.pack(side="left")
        self.mode_select.bind("<<ComboboxSelected>>", self.change_mode)
        self.header_check = ttk.Checkbutton(modes, text="項目名を残す", variable=self.default_headers, command=self.change_header_defaults)
        self.header_check.pack(side="right")
        hint = ttk.Frame(right)
        hint.pack(fill="x", pady=pad(3, 6))
        self.wrapping(ttk.Label(hint, textvariable=self.mode_hint, style="Hint.TLabel")).pack(anchor="w")
        bar = ttk.Frame(right)
        bar.pack(side="bottom", fill="x", pady=pad(8, 0))
        self.edit_columns_btn = ttk.Button(bar, text="選んだ列を変更…", command=self.toggle_rules)
        self.edit_columns_btn.pack(side="right")
        self.edit_hint = tk.StringVar(value=EDIT_HINT)
        ttk.Label(bar, textvariable=self.edit_hint, style="Hint.TLabel").pack(side="left")
        self.tabs = ttk.Notebook(right)
        self.tabs.pack(fill="both", expand=True)
        fields, source = ttk.Frame(self.tabs), ttk.Frame(self.tabs, padding=pad(6, 4))
        self.tabs.add(fields, text="列の種類")
        self.tabs.add(source, text="元の表（この画面だけ）")
        area, self.table = table(fields, self.theme, columns=("source", "label", "kind", "pattern", "keep", "link"), height=4, selectmode="extended",
                                 displaycolumns=("source", "label", "kind", "keep"))
        area.pack(fill="both", expand=True)
        for key, name, width in (("source", "列", 48), ("label", "元の項目名", 210), ("kind", "入れるデータ", 170), ("pattern", "ID形式", 100), ("keep", "項目名", 80), ("link", "連動", 90)):
            self.table.heading(key, text=name, anchor="w")
            self.table.column(key, width=px(width), minwidth=px(40), stretch=key in ("label", "kind"))
        self.table.bind("<<TreeviewSelect>>", self.choose_field)
        self.table.bind("<Double-1>", lambda e: self.toggle_rules() if self.table.identify_region(e.x, e.y) == "cell" else None)
        self.table.bind("<Return>", lambda e: self.toggle_rules())
        ttk.Checkbutton(source, text="元の値を表示する（保存や送信はしません）", variable=self.show_source, command=self.render_source).pack(anchor="w", pady=pad(0, 4))
        area, self.source_table = table(source, self.theme, height=4)
        area.pack(fill="both", expand=True)

    # --- state -----------------------------------------------------------------------
    def reset_detail(self):
        self.dirty = False
        self.mode.set("標準")
        self.mode_hint.set(MODES["標準"])
        for var, value in ((self.palette, False), (self.coordinates, True), (self.default_headers, True), (self.show_source, False), (self.keep_sheet, False)):
            var.set(value)
        self.header_check.configure(state="normal")
        self.edit_columns_btn.configure(state="normal")
        self.edit_hint.set(EDIT_HINT)
        self.edit_layout_btn.configure(state="normal")
        self.tabs.tab(1, state="normal")
        self.tabs.select(0)
        self.sheets.delete(0, "end")
        self.table.delete(*self.table.get_children())
        self.render_source()

    def fill_detail(self):
        self.sheets.delete(0, "end")
        for r in self.project.regions:
            self.sheets.insert("end", region_name(r))
        n = len(risks(self.project))
        self.notice_count.set(f"元の表の情報（確認 {n}件）" if n else "元の表の情報")
        self.sheets.selection_set(0)
        self.choose_sheet()

    def changed(self):
        self.dirty = True
        self.invalidate()

    def leave_detail(self):
        if self.dirty or self.candidate is None:
            self.regenerate()
        else:
            self.show_page(2)

    def rule_of(self, r, f):
        return self.rules.get((r.key, f.column), Rule(f.kind, f.pattern if f.kind == "id" else ""))

    def change_mode(self, event=None):
        mode = self.mode.get()
        self.mode_hint.set(MODES[mode])
        off = mode == "機密構造保護"
        self.header_check.configure(state="disabled" if off else "normal")
        self.edit_columns_btn.configure(state="disabled" if off else "normal")
        self.edit_hint.set("" if off else EDIT_HINT)
        self.changed()
        for f in self.active.fields if self.active else ():  # Keep the selection.
            self.table.item(str(f.column), values=self.column_row(f))

    def change_header_defaults(self):
        if self.project:
            for r in self.project.regions:
                for f in r.fields:
                    self.rules[(r.key, f.column)] = replace(self.rule_of(r, f), approved_label=self.default_headers.get())
            self.changed()
            self.choose_sheet()

    def show_notices(self):
        items = notices(self.project) if self.project else []
        messagebox.showinfo("元の表の情報", "\n\n".join(items) if items else "特にお知らせすることはありません。")

    # --- table and column lists ------------------------------------------------------
    def render_source(self):
        view = self.source_table
        view.delete(*view.get_children())
        if not self.active:
            view.configure(columns=())
            return
        view.configure(columns=["row"] + [f"c{f.column}" for f in self.active.fields])
        view.heading("row", text="行")
        view.column("row", width=self.theme.px(48), stretch=False)
        for f in self.active.fields:
            view.heading(f"c{f.column}", text=get_column_letter(f.column))
            view.column(f"c{f.column}", width=self.theme.px(max(80, min(250, f.width * 8))), stretch=False)
        for row, values in self.active.preview:
            view.insert("", "end", values=(row, *(values if self.show_source.get() else ("●" if v else "" for v in values))))

    def choose_sheet(self, event=None):
        if not self.project or not self.sheets.curselection():
            return
        r = self.active = self.project.regions[self.sheets.curselection()[0]]
        self.range_var.set(f"{get_column_letter(r.left)}{r.top}:{get_column_letter(r.right)}{r.bottom}")
        self.depth_var.set(str(r.header_depth))
        self.keep_sheet.set(r.sheet in self.approved_sheets)
        self.region_count.set(str(self.region_rows.get(r.key, "")))
        self.table.delete(*self.table.get_children())
        for f in r.fields:
            self.table.insert("", "end", iid=str(f.column), values=self.column_row(f))
        rows = self.table.get_children()
        if rows:
            self.table.selection_set(rows[0])
            self.table.focus(rows[0])
            self.choose_field()
        self.render_source()

    def column_row(self, f):
        # The protected mode leaves the choices aside: show what it does instead.
        rule = Rule(protected_kind(f.kind)) if self.mode.get() == "機密構造保護" else self.rule_of(self.active, f)
        return (get_column_letter(f.column), " ".join(f.label.split()), kind_name(rule.kind, (rule.parameters,)), rule.pattern,
                "残す" if rule.approved_label else "隠す", rule.link)

    @staticmethod
    def typed(rule):
        """The range as the user may edit it. The part of a name or the columns of a total follow from the table."""
        return "" if rule.kind in PLANNED else rule.parameters

    def choose_field(self, event=None):
        if not self.active or not self.table.selection():
            return
        f = self.field(int(self.table.selection()[0]))
        rule = self.rule_of(self.active, f)
        self.kind.set(KIND_NAMES[rule.kind])
        self.pattern.set(rule.pattern)
        self.keep.set(rule.approved_label)
        self.link.set(rule.link)
        self.category_count.set(str(rule.category_count or f.category_count))
        self.role.set(ROLES[rule.link_role])
        self.blank_every.set(str(rule.blank_every))
        self.parameters.set(self.typed(rule))

    def field(self, column):
        return next(f for f in self.active.fields if f.column == column)

    # --- column dialog ---------------------------------------------------------------
    def toggle_rules(self):
        if not self.active or not self.table.selection() or self.mode.get() == "機密構造保護":
            return
        self.choose_field()
        px, pad = self.theme.px, self.theme.pad
        chosen = [self.field(int(i)) for i in self.table.selection()]
        d = self._dialog("列の設定")
        wrap = ttk.Frame(d, padding=px(16))
        wrap.pack(fill="both", expand=True)
        name = f"「{short(chosen[0].label)}」" if len(chosen) == 1 and chosen[0].label else f"{len(chosen)}列をまとめて変更します"
        ttk.Label(wrap, text=name, style="Strong.TLabel").pack(anchor="w", pady=pad(0, 8))
        tabs = ttk.Notebook(wrap)
        tabs.pack(fill="both", expand=True)
        basic, detail, ids = (ttk.Frame(tabs, padding=px(14)) for _ in range(3))
        for frame, text in ((basic, "基本"), (detail, "値の範囲・空欄"), (ids, "ID・表のつながり")):
            tabs.add(frame, text=text)
        kinds = [k for k in KIND_NAMES if (k != "formula" or all(f.formula_template for f in chosen)) and (k != "derived" or all(f.derived for f in chosen)) and (k != "retain" or self.mode.get() == "カスタム")]
        ttk.Label(basic, text="入れるデータ").grid(row=0, column=0, sticky="w", pady=px(4), padx=pad(0, 12))
        first = ttk.Combobox(basic, state="readonly", textvariable=self.kind, values=[KIND_NAMES[k] for k in kinds], width=24, height=20)
        first.grid(row=0, column=1, sticky="ew")
        ttk.Checkbutton(basic, text="項目名を残す", variable=self.keep).grid(row=1, column=0, columnspan=2, sticky="w", pady=px(8))
        if len(chosen) == 1 and chosen[0].formula_template:
            ttk.Label(basic, text=f"元の計算式：{short(chosen[0].formula_template[1], 60)}", style="Hint.TLabel", wraplength=px(400)).grid(row=2, column=0, columnspan=2, sticky="w")
        for row, label, var, lo, hi in ((0, "選択肢の数", self.category_count, 1, 32), (1, "何行ごとに空欄にするか（0は空欄なし）", self.blank_every, 0, 1000)):
            ttk.Label(detail, text=label).grid(row=row, column=0, sticky="w", pady=px(4), padx=pad(0, 12))
            ttk.Spinbox(detail, from_=lo, to=hi, textvariable=var, width=8).grid(row=row, column=1, sticky="w")
        ttk.Label(detail, text="値の範囲").grid(row=2, column=0, sticky="w", pady=px(4))
        ttk.Entry(detail, textvariable=self.parameters, width=28).grid(row=2, column=1, sticky="ew")
        ttk.Label(detail, text="数値：最小,最大,小数の桁数（例 0,100,0）\n日付：開始日,終了日（例 2025-04-01,2026-03-31）\n時刻：開始,終了（例 09:00,17:30）\n日時：日付と時刻の範囲を続ける（例 2025-04-01,2026-03-31,09:00,17:30）\n合計式：足す列（例 A,B）", style="Hint.TLabel").grid(row=3, column=0, columnspan=2, sticky="w", pady=px(8))
        for row, label, var in ((0, "ID形式（D＝数字、U・L＝英字）", self.pattern), (1, "同じIDを使う列どうしのグループ名", self.link)):
            ttk.Label(ids, text=label).grid(row=row, column=0, sticky="w", pady=px(4), padx=pad(0, 12))
            ttk.Entry(ids, textvariable=var, width=20).grid(row=row, column=1, sticky="ew")
        ttk.Label(ids, text="つながり方").grid(row=2, column=0, sticky="w", pady=px(4))
        ttk.Combobox(ids, state="readonly", textvariable=self.role, values=list(ROLES.values()), width=20).grid(row=2, column=1, sticky="ew")
        buttons = ttk.Frame(wrap)
        buttons.pack(fill="x", pady=pad(12, 0))
        ttk.Button(buttons, text="キャンセル", command=d.destroy).pack(side="right")
        ttk.Button(buttons, text="変更する", style="Primary.TButton", command=lambda: self.apply() and d.destroy()).pack(side="right", padx=px(8))
        self._show(d, first)
        self.choose_field()

    def approve_kind(self, r, f, kind):
        """Extra confirmation where original content would be kept. Returns True to continue."""
        if kind == "formula":
            return messagebox.askyesno("計算式を残す", f"次の計算式をそのまま残します。式に組織の秘密が含まれていないか確認してください。\n\n{short(f.formula_template[1], 200)}\n\n残しますか？")
        if kind == "retain":
            if not f.retention_safe:
                messagebox.showerror("元の値を残す", "計算式やエラーを含む列は、元の値を残せません。")
                return False
            return messagebox.askyesno("元の値を残す", f"「{short(f.label) or '名前のない列'}」の元の値を、そのまま出力します。\n\nこの列に、個人情報や組織の秘密が1件も含まれていないことを確認しましたか？", default="no")
        return True

    def apply(self):
        if not self.active or not self.table.selection():
            return False
        selected, k = [int(i) for i in self.table.selection()], REVERSE[self.kind.get()]
        if len(selected) > 1 and (k in {"retain", "sum", "formula"} or (k == "id" and self.link.get().strip())):
            messagebox.showinfo("列の設定", "元の値・計算式を残す設定と、IDのつながりは、1列ずつ設定してください。")
            return False
        if k == "retain" and self.mode.get() != "カスタム":
            messagebox.showinfo("元の値を残す", "元の値を残すには、作り方で「カスタム」を選んでください。")
            return False
        try:
            count, blank = int(self.category_count.get()) if k == "category" else 0, int(self.blank_every.get())
            if not 0 <= blank <= 1000 or (k == "category" and not 1 <= count <= 32):
                raise ValueError()
        except ValueError:
            messagebox.showerror("列の設定", "選択肢の数は1〜32、空欄の間隔は0〜1000で入力してください。")
            return False
        f = self.field(selected[0])
        if not self.approve_kind(self.active, f, k):
            return False
        if k in ("retain", "formula", "remove"):
            blank = 0
        if k == "retain":
            self.rows.set(self.SAME)
        role = next(key for key, text in ROLES.items() if text == self.role.get())
        # A range left as it was belongs to the old kind of data; the heading may suggest one for the new kind.
        old, entered = self.rule_of(self.active, f), self.parameters.get().strip()
        follow = k in PLANNED or (k != old.kind and entered == self.typed(old))
        rule = Rule(k, self.pattern.get().strip() if k == "id" else "", self.keep.get(), self.link.get().strip() if k == "id" else "", count,
                    role if k == "id" else "row", blank, k == "retain", entered if k in {"number", "date", "datetime", "time", "sum"} else "", k == "formula")
        for column in selected:
            # Which part of a name to write follows each column's own heading, too.
            self.rules[(self.active.key, column)] = replace(rule, parameters=options_for(self.field(column), k, rule.approved_label)) if follow and k != "sum" else rule
        if k == "formula":
            self.rules = keep_formula(self.project, self.rules, (self.active.key, f.column))
            self.rules[(self.active.key, f.column)] = rule
        self.after_edit(selected)
        return True

    def batch_labels(self, keep):
        if not self.active or not self.table.selection():
            return
        selected = [int(i) for i in self.table.selection()]
        for column in selected:
            f = self.field(column)
            self.rules[(self.active.key, column)] = replace(self.rule_of(self.active, f), approved_label=keep)
        self.after_edit(selected)

    def after_edit(self, columns):
        self.changed()
        self.choose_sheet()
        self.table.selection_set([str(c) for c in columns])
        self.table.see(str(columns[0]))
        self.choose_field()

    # --- table options ---------------------------------------------------------------
    def toggle_layout(self):
        if not self.active:
            return
        px, pad = self.theme.px, self.theme.pad
        d = self._dialog("行数・配置・書式")
        frame = ttk.Frame(d, padding=px(18))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="この表だけの行数（空欄なら全体と同じ）").grid(row=0, column=0, sticky="w", padx=pad(0, 12))
        entry = ttk.Spinbox(frame, from_=0, to=1000, textvariable=self.region_count, width=8)
        entry.grid(row=0, column=1, sticky="w")
        ttk.Separator(frame).grid(row=1, column=0, columnspan=2, sticky="ew", pady=px(12))
        for row, label, var, call in ((2, "元と同じセルの位置に作る", self.coordinates, self.changed), (3, "色も近い色で再現する", self.palette, self.changed), (4, "元のシート名を残す", self.keep_sheet, self.sheet_approval)):
            ttk.Checkbutton(frame, text=label, variable=var, command=call).grid(row=row, column=0, columnspan=2, sticky="w", pady=px(2))
        ttk.Button(frame, text="閉じる", style="Primary.TButton", command=lambda: self.apply_region_count() and d.destroy()).grid(row=5, column=0, columnspan=2, sticky="e", pady=pad(14, 0))
        self._show(d, entry)

    def apply_region_count(self):
        value = self.region_count.get().strip()
        try:
            count = int(value) if value else None
            if count is not None and not 0 <= count <= 1000:
                raise ValueError()
        except ValueError:
            messagebox.showerror("行数", "行数は0〜1000、または空欄にしてください。")
            return False
        if self.region_rows.get(self.active.key) != count:
            self.region_rows.pop(self.active.key, None)
            if count is not None:
                self.region_rows[self.active.key] = count
            self.changed()
        return True

    def sheet_approval(self):
        if self.keep_sheet.get():
            if not messagebox.askyesno("シート名を残す", f"「{self.active.label}」をそのまま残します。シート名に組織の秘密が含まれていませんか？\n\n残しますか？"):
                self.keep_sheet.set(False)
                return
            self.approved_sheets.add(self.active.sheet)
        else:
            self.approved_sheets.discard(self.active.sheet)
        self.changed()

    # --- table ranges ----------------------------------------------------------------
    def edit_layout(self):
        if not self.path or self.update_busy:
            return
        found = self.manual_layout(self.path)
        if found is not None:
            self.project, self.region_rows, self.approved_sheets = found, {}, set()
            self.rules, self.answered = default_rules(found), set()
            self.show_source.set(False)
            self.fill_detail()
            self.changed()

    def manual_layout(self, path):
        px, pad = self.theme.px, self.theme.pad
        try:
            layouts, proposals = self.work("表を探しています…", lambda: (scan_layouts(path), {i: items for i, _, items in scan_layouts(path, proposals=True)}))
        except Exception as exc:
            messagebox.showerror("読み込めませんでした", explain(exc))
            return None
        d = self._dialog("表の範囲")
        outer = ttk.Frame(d, padding=px(18))
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="使うシートと、表の範囲を指定してください。", style="Strong.TLabel").pack(anchor="w")
        ttk.Label(outer, text="1枚に表が2つ以上あるときは、「A1:C10,E1:G8」「1,2」のようにカンマで区切ります。", style="Hint.TLabel").pack(anchor="w", pady=pad(2, 10))
        frame = ttk.Frame(outer)
        frame.pack(fill="both", expand=True)
        for column, text in enumerate(("シート", "表の範囲", "項目名の行数")):
            ttk.Label(frame, text=text, style="Hint.TLabel").grid(row=0, column=column, sticky="w", padx=px(4))
        entries = []
        for i, (idx, title, box) in enumerate(layouts, 1):
            now = [r for r in self.project.regions if r.sheet == idx] if self.project else []
            found = [(f"{get_column_letter(r.left)}{r.top}:{get_column_letter(r.right)}{r.bottom}", r.header_depth) for r in now] or proposals.get(idx) or [(box, 1)]
            enabled = tk.BooleanVar(value=bool(now) if self.project else True)
            rng, depth = tk.StringVar(value=",".join(str(a) for a, _ in found)), tk.StringVar(value=",".join(str(b) for _, b in found))
            ttk.Checkbutton(frame, text=short(title, 20), variable=enabled).grid(row=i, column=0, sticky="w", pady=px(2))
            ttk.Entry(frame, textvariable=rng, width=34).grid(row=i, column=1, padx=px(4))
            ttk.Entry(frame, textvariable=depth, width=12).grid(row=i, column=2, padx=px(4))
            entries.append((idx, enabled, rng, depth))
        result = []

        def suggest():
            for i, enabled, rng, depth in entries:
                if enabled.get() and proposals.get(i):
                    rng.set(",".join(a for a, _ in proposals[i]))
                    depth.set(",".join(str(b) for _, b in proposals[i]))

        def confirm():
            try:
                selected = {i: [part.strip() for part in r.get().split(",")] for i, e, r, h in entries if e.get()}
                depths = {i: [int(part) for part in h.get().split(",")] for i, e, r, h in entries if e.get()}
                depths = {i: v[0] if len(v) == 1 else v for i, v in depths.items()}
                if not selected:
                    raise ValueError()
                result.append(load_project(path, selected, depths))
            except Exception:
                messagebox.showerror("表の範囲", "範囲と項目名の行数を確認してください。表の中身に結合セルがある範囲は指定できません。", parent=d)
                return
            d.destroy()

        buttons = ttk.Frame(outer)
        buttons.pack(fill="x", pady=pad(14, 0))
        ttk.Button(buttons, text="自動で見つけた範囲に戻す", command=suggest).pack(side="left", padx=pad(0, 24))
        ttk.Button(buttons, text="キャンセル", command=d.destroy).pack(side="right")
        ttk.Button(buttons, text="この範囲を使う", style="Primary.TButton", command=confirm).pack(side="right", padx=px(8))
        self._show(d)
        return result[0] if result else None
