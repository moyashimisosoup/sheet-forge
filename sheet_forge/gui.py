"""Main window: paste a table, get a dummy one. Settings and questions are optional."""
from __future__ import annotations
import io
import json
import os
import sys
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import replace
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.utils import get_column_letter
from . import export_preferences, paste, update
from .core import ForgeError, save_candidate, write_new
from .desktop import Desktop, table
from .detail import DetailSettings, region_name
from .launcher import signal_ready
from .package import packaged
from .messages import REMARKS, blocked_reason, explain, file_problem
from .plan import KIND_NAMES, answer, default_rules, finish, keep_formula, kind_name, questions, rule_for, short
from .privacy import ensure_exportable
from .schema_import import load_schema
from .studio import load_project
from .theme import ACCENT, ACCENT_LINE, ACCENT_SOFT, CARD, LINE, Theme
from .update_actions import UpdateActions
from .version import EVALUATION, SUFFIX, TRUSTED_SIGNER_SHA256, VERSION

PREVIEW_ROWS = 30
MENU_KINDS = ("name", "kana", "email", "phone", "address", "postal", "id", "serial", "category", "number", "date", "datetime", "time", "bool", "text", "blank")
INVENTED = ("架野 そら", "架山 うみ", "架川 りく", "架島 はる", "架原 なぎ", "架田 いと", "架沢 れお", "架本 ふみ")


def sample():
    """An invented table for a first try."""
    Cell = paste.Cell
    rows = [[Cell(x) for x in ("会員番号", "氏名", "電話番号", "申込日", "コース", "担当", "金額")]]
    from datetime import date
    for i, name in enumerate(INVENTED, 1):
        rows.append([Cell(f"ZZ-{i:04d}"), Cell(name), Cell(f"000-0000-{9000 + i}"), Cell(date(2025, 4, i), "yyyy/mm/dd"),
                     Cell("体験" if i % 2 else "通常"), Cell(INVENTED[-i][:2]), Cell(1500 * i, "#,##0")])
    return rows, []


class StudioApp(Desktop, DetailSettings, UpdateActions):
    SAME = "元と同じ"

    def __init__(self, root):
        self.root = root
        root.title(f"Sheet Forge {VERSION}{SUFFIX}")
        self.theme = Theme(root)
        self.install()
        self.pending_update = self.notified_update = self.online_candidate = self.online_checked = None
        self.update_busy = self.input_busy = False
        self.hide_reminder = export_preferences.hidden()
        self.forget()
        px, pad = self.theme.px, self.theme.pad
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = min(px(1080), sw - px(40)), min(px(740), sh - px(90))
        root.geometry(f"{width}x{height}+{(sw - width) // 2}+{max(0, (sh - height) // 3)}")
        root.minsize(min(px(760), width), min(px(500), height))
        self._header()
        self.status = tk.StringVar()
        foot = ttk.Frame(root, padding=pad(20, 0, 20, 10))
        foot.pack(side="bottom", fill="x")
        self.wrapping(ttk.Label(foot, textvariable=self.status), 20).pack(anchor="w")
        self.workspace = ttk.Frame(root, padding=pad(20, 6, 20, 6))
        self.workspace.pack(fill="both", expand=True)
        self.pages = [ttk.Frame(self.workspace) for _ in range(3)]
        self.page = 0
        self._input_page(self.pages[0])
        self.build_detail(self.pages[1])
        self._result_page(self.pages[2])
        for key in ("<Control-v>", "<Control-V>"):
            root.bind(key, self.paste_key)
        for key in ("<Control-s>", "<Control-S>"):
            root.bind(key, lambda e: self.save() if self.page == 2 else None)
        if self.updates:
            root.after(1200, self.auto_tick)
        self.show_page(0)

    # --- frame and pages -------------------------------------------------------------
    def _header(self):
        px, pad = self.theme.px, self.theme.pad
        header = ttk.Frame(self.root, padding=pad(20, 12, 14, 6))
        header.pack(fill="x")
        ttk.Label(header, text="Sheet Forge", style="Title.TLabel").pack(side="left")
        self.steps = []
        steps = ttk.Frame(header)
        steps.pack(side="left", padx=pad(26, 0))
        for i, text in enumerate(("1 表を貼り付ける", "2 元の情報を消す", "3 ダミーを受け取る")):
            if i:
                ttk.Label(steps, text="→", style="Step.TLabel").pack(side="left", padx=px(8))
            step = ttk.Label(steps, text=text, style="Step.TLabel")
            step.pack(side="left")
            self.steps.append(step)
        more = ttk.Menubutton(header, text="その他")
        more.pack(side="right")
        self.update_btn = ttk.Button(header, text="更新を確認", style="Quiet.TButton", command=self.check_online)
        self.updates = not packaged()  # The Store updates its own packages.
        self.auto_check = tk.BooleanVar(value=self.updates and update.auto_enabled())
        self.online_check = tk.BooleanVar(value=self.updates and update.online_enabled())
        menu = self.menu = tk.Menu(more, tearoff=False)
        more.configure(menu=menu)
        menu.add_command(label="構造JSONから作る…", command=self.open_json)
        menu.add_command(label="AIなどで使うときの注意", command=self.sharing_help)
        menu.add_command(label="保存時の注意をまた表示する", command=self.restore_reminder)
        menu.add_separator()
        if self.updates:
            self._update_menu(menu)
            menu.add_separator()
        self.licenses = Path(sys.executable).parent / "THIRD_PARTY_NOTICES.txt"
        if getattr(sys, "frozen", False) and self.licenses.is_file():
            menu.add_command(label="使用しているソフトウェアのライセンス", command=lambda: os.startfile(str(self.licenses)))
        menu.add_command(label=f"バージョン {VERSION}{SUFFIX}", state="disabled")

    def _update_menu(self, menu):
        menu.add_command(label="新しい版を確認する", command=self.check_online)
        menu.add_checkbutton(label="起動中に新しい版を自動で確認する", variable=self.online_check, command=self.change_online)
        menu.add_command(label="配布ページを開く", command=self.open_evaluation_page)
        local = tk.Menu(menu, tearoff=False)
        local.add_command(label="ダウンロードした更新の保存先を開く", command=self.open_updates)
        local.add_command(label="更新フォルダーを確認する", command=self.check_update)
        local.add_checkbutton(label="更新フォルダーを自動で確認する", variable=self.auto_check, command=self.change_auto)
        if TRUSTED_SIGNER_SHA256:
            menu.add_cascade(label="手元のファイルで更新する", menu=local)
        else:  # Without a trusted signer a local file can never be applied from here.
            menu.add_command(label="ダウンロードした更新の保存先を開く", command=self.open_updates)

    def _input_page(self, page):
        px, pad = self.theme.px, self.theme.pad
        outer = self.card(page, (24, 20), LINE)
        outer.pack(fill="both", expand=True, pady=pad(4, 6))
        box = ttk.Frame(outer, style="Card.TFrame")
        box.place(relx=.5, rely=.46, anchor="center")
        ttk.Label(box, text="Excelの表を貼り付けるだけで、ダミーデータができます", style="Card.Big.TLabel").pack()
        ttk.Label(box, text="氏名や連絡先などの中身を、架空のデータに入れ替えます。\nAIへの相談や、動作の確認に使える表になります。", style="Card.Large.TLabel", justify="center").pack(pady=pad(10, 24))
        self.paste_btn = ttk.Button(box, text="貼り付け", style="Huge.Primary.TButton", command=self.paste)
        self.paste_btn.pack()
        ttk.Label(box, text="Excelで表を選んで Ctrl+C　→　この画面で Ctrl+V", style="Card.TLabel").pack(pady=pad(12, 20))
        row = ttk.Frame(box, style="Card.TFrame")
        row.pack()
        ttk.Button(row, text="ファイルを選ぶ", style="Card.Quiet.TButton", command=self.open).pack(side="left", padx=px(6))
        ttk.Button(row, text="見本の表で試す", style="Card.Quiet.TButton", command=self.try_sample).pack(side="left", padx=px(6))
        ttk.Label(outer, text="元の表は変わりません。貼り付けた内容を外部に送ることもありません。" + ("\n評価版のため、実在の個人情報ではなく、架空の表でお試しください。" if EVALUATION else ""), style="Card.Hint.TLabel", justify="center").pack(side="bottom")

    def _result_page(self, page):
        px, pad = self.theme.px, self.theme.pad
        top = ttk.Frame(page)
        top.pack(fill="x")
        side = self.choices = ttk.Frame(top)
        side.pack(side="right", anchor="n")
        ttk.Label(side, text="行数").pack(side="left", padx=pad(0, 6))
        self.rows = tk.StringVar(value="10")
        self.rows_box = ttk.Combobox(side, textvariable=self.rows, values=("10", "30", "100", "300", self.SAME), width=9)
        self.rows_box.pack(side="left")
        for event in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
            self.rows_box.bind(event, self.rows_changed)
        self.detail_btn = ttk.Button(side, text="細かい設定", command=self.open_detail)
        self.detail_btn.pack(side="left", padx=pad(12, 0))
        words = self.words = ttk.Frame(top)
        words.pack(side="left", fill="x", expand=True, padx=pad(0, 16))
        self.headline, self.summary = tk.StringVar(), tk.StringVar()
        ttk.Label(words, textvariable=self.headline, style="Title.TLabel").pack(anchor="w")
        self.wrapping(ttk.Label(words, textvariable=self.summary, style="Hint.TLabel")).pack(anchor="w", pady=pad(2, 0))
        foot = self.foot = ttk.Frame(page)
        foot.pack(side="bottom", fill="x", pady=pad(10, 0))
        outputs = self.outputs = ttk.Frame(foot)
        outputs.pack(side="right")
        self.save_btn = ttk.Button(outputs, text="Excelファイルで保存", style="Primary.TButton", command=self.save)
        self.save_btn.pack(side="right")
        self.copy_btn = ttk.Button(outputs, text="コピー", command=self.copy)
        self.copy_btn.pack(side="right", padx=px(8))
        self.schema_btn = ttk.Button(outputs, text="構造JSONを保存", style="Quiet.TButton", command=self.save_schema)
        self.schema_btn.pack(side="right")
        self.restart_btn = ttk.Button(foot, text="別の表で作る", command=self.restart)
        self.restart_btn.pack(side="left")
        self.folder_btn = ttk.Button(foot, text="保存先を開く", style="Quiet.TButton", command=self.open_folder)
        self.question_area = ttk.Frame(page)
        self.question_area.pack(fill="x", pady=pad(8, 0))
        self.chooser = ttk.Frame(page)
        ttk.Label(self.chooser, text="表").pack(side="left", padx=pad(0, 6))
        self.output_choice = ttk.Combobox(self.chooser, state="readonly", width=44)
        self.output_choice.pack(side="left")
        self.output_choice.bind("<<ComboboxSelected>>", self.render_output)
        self.preview_note = tk.StringVar()
        self.note_label = ttk.Label(page, textvariable=self.preview_note, style="Hint.TLabel")
        self.note_label.pack(side="bottom", anchor="w", pady=pad(4, 0))
        self.grid_area, self.output_table = table(page, self.theme, height=4, selectmode="none")
        self.grid_area.pack(fill="both", expand=True, pady=pad(10, 0))
        self.output_table.tag_configure("kinds", background=ACCENT_SOFT, foreground=ACCENT)
        self.output_table.bind("<Button-1>", self.column_click)
        for key in ("<Return>", "<space>", "<App>") if self.root.tk.call("tk", "windowingsystem") == "win32" else ("<Return>", "<space>"):
            self.output_table.bind(key, self.columns_key)
        self.output_table.bind("<Motion>", lambda e: self.output_table.configure(cursor="hand2" if self.column_at(e) else ""))

    def show_page(self, i):
        if (i and not self.project) or self.working:
            return
        for page in self.pages:
            page.pack_forget()
        self.pages[i].pack(fill="both", expand=True)
        self.page = i
        blocked = i == 2 and "decision_block" in self.project.notices
        for j, step in enumerate(self.steps):
            step.configure(style="Active.Step.TLabel" if j == (1 if blocked else i) else "Step.TLabel")
        if i == 0 and self.updates:
            self.update_btn.pack(side="right", padx=self.theme.pad(0, 4))
        else:
            self.update_btn.pack_forget()
        (self.paste_btn, self.back_btn, self.restart_btn if blocked else self.save_btn)[i].focus_set()

    # --- input -----------------------------------------------------------------------
    def forget(self):
        """Drop everything read from the source."""
        self.path = self.project = self.active = self.grid = self.saved = None
        self.candidate = self.report = self.asked = None
        self.rules, self.used, self.region_rows, self.approved_sheets, self.answered = {}, {}, {}, set(), set()
        self.notes, self.result_notes, self.previews, self.columns, self.headings, self.shown_rows = [], [], [], [], True, "10"

    def reset(self):
        self.forget()
        self.rows.set("10")
        self.reset_detail()
        self.render_result()
        self.status.set("")
        self.show_page(0)

    def restart(self):
        self.reset()

    def blocked_by_other_work(self):
        if self.update_busy:
            messagebox.showinfo("更新", "更新の処理が終わるまでお待ちください。")
        return self.update_busy or self.input_busy or self.working

    def paste_key(self, event):
        if self.root.focus_get() is not None and self.root.focus_get().winfo_class() in ("TEntry", "TSpinbox", "Entry") or self.page == 1:
            return None
        if self.root.focus_get() is self.rows_box and self.page == 2:
            return None
        if self.page == 0 or messagebox.askyesno("貼り付け", "いまの結果を閉じて、新しく貼り付けた表で作りますか？"):
            self.paste()
        return "break"

    def paste(self):
        if self.blocked_by_other_work():
            return
        self.input_busy = True
        try:
            clip = paste.read_clipboard(self.root.winfo_id())
            if clip.file is None and not clip.sheet_xml and not clip.text.strip():
                raise ForgeError("Nothing to paste", code="not_table")
        except ForgeError as exc:
            messagebox.showinfo("貼り付け", explain(exc))
            return
        finally:
            self.input_busy = False
        if clip.file is None:
            self.open_grid(lambda: paste.grid(clip))
        elif clip.file.suffix.lower() == ".json":
            self.open_schema(clip.file)
        else:
            self.open_project(clip.file)

    def try_sample(self):
        if not self.blocked_by_other_work():
            self.open_grid(sample)

    def open_grid(self, read, headings=True):
        def load():
            cells = read()
            return cells, paste.project_from_grid(*cells, headings=headings)
        self.input_busy = True
        try:
            cells, project = self.work("元の情報を消しています…", load)
        except Exception as exc:
            messagebox.showinfo("貼り付け", explain(exc) if getattr(exc, "code", "") or isinstance(exc, ForgeError) else "表として読み取れませんでした。Excelで表の範囲を選んで、もう一度コピーしてください。")
            return
        finally:
            self.input_busy = False
        self.start(project, grid=cells, headings=headings)

    def open(self):
        if self.blocked_by_other_work():
            return
        name = filedialog.askopenfilename(title="Excelファイルを選ぶ", filetypes=[("Excelファイル（.xlsx）", "*.xlsx")])
        if name:
            self.open_project(Path(name))

    def open_json(self):
        if self.blocked_by_other_work():
            return
        name = filedialog.askopenfilename(title="構造JSONを選ぶ", filetypes=[("Sheet Forgeの構造JSON", "*.json")])
        if name:
            self.open_schema(Path(name))

    def open_project(self, p):
        if self.blocked_by_other_work():
            return
        problem = file_problem(p)
        if problem:
            messagebox.showinfo("読み込めませんでした", problem)
            return
        self.input_busy = True
        try:
            try:
                project = self.work("元の情報を消しています…", lambda: load_project(p, auto=True))
            except Exception as exc:
                if not messagebox.askyesno("読み込めませんでした", explain(exc) + "\n\n表の範囲を自分で指定しますか？"):
                    return
                self.project = None
                project = self.manual_layout(p)
                if project is None:
                    self.reset()
                    return
        finally:
            self.input_busy = False
        self.start(project, path=p)

    def open_schema(self, p):
        if self.blocked_by_other_work():
            return
        self.input_busy = True
        try:
            imported = self.work("構造JSONを読み込んでいます…", lambda: load_schema(p))
        except Exception:
            messagebox.showinfo("読み込めませんでした", "Sheet Forgeで保存した構造JSONではないか、内容が変更されています。もう一度保存したものを選んでください。")
            return
        finally:
            self.input_busy = False
        self.start(imported.project, imported=imported)

    def start(self, project, *, path=None, grid=None, headings=True, imported=None):
        self.reset()
        self.project, self.path, self.grid, self.headings = project, path, grid, headings
        self.rules = imported.rules if imported else default_rules(project)
        if imported:
            self.approved_sheets, self.answered = set(imported.sheets), {("risky",)}
            self.rows.set(self.SAME)
            self.palette.set(imported.styles)
            if imported.substitutions:
                self.notes = [f"元の値や計算式を使っていた{imported.substitutions}列は、架空のデータにしました。"]
        if not path:
            self.edit_layout_btn.configure(state="disabled")
        if imported:
            self.tabs.tab(1, state="disabled")
        self.fill_detail()
        self.regenerate()

    # --- generation ------------------------------------------------------------------
    def invalidate(self):
        self.candidate = self.report = self.saved = None
        self.status.set("")  # "Saved" would be about the previous result.

    def row_request(self):
        """(rows or None, per-table rows, notes)"""
        if self.rows.get().strip() != self.SAME:
            return int(self.rows.get()), dict(self.region_rows), []
        large = {r.key: 1000 for r in self.project.regions if r.visible_rows > 1000 and r.key not in self.region_rows}
        return None, {**large, **self.region_rows}, ["1つの表につき1,000行までにしました。"] if large else []

    def rows_changed(self, event=None):
        if self.page != 2 or self.working or not self.project or self.rows.get() == self.shown_rows:
            return
        text = self.rows.get().strip().removesuffix("行").strip()
        if text != self.SAME and not (text.isascii() and text.isdigit() and int(text) <= 1000):
            self.rows.set(self.shown_rows)
            messagebox.showinfo("行数", "行数は0〜1000で入力してください。")
            return
        self.rows.set(text)
        self.regenerate()

    def regenerate(self):
        """Rebuild the result from the current rules. Shows the result page, or the reason it stopped."""
        self.invalidate()
        if "decision_block" in self.project.notices:
            self.render_result()
            self.show_page(2)
            return
        rows, region_rows, notes = self.row_request()
        project, rules, sheets = self.project, dict(self.rules), set(self.approved_sheets)
        options = dict(mode=self.mode.get(), coordinates=self.coordinates.get(), region_rows=region_rows, palette=self.palette.get())

        def make():
            raw, report, used, more = finish(project, rows, rules, sheets, **options)
            return raw, report, used, more, read_previews(raw, report)
        try:
            raw, report, self.used, more, self.previews = self.work("ダミーデータを作っています…", make)
        except Exception as exc:
            self.previews = []
            messagebox.showinfo("作れませんでした", explain(exc))
            self.render_result()
            self.show_page(1)
            return
        self.candidate, self.report, self.dirty, self.shown_rows = raw, report, False, self.rows.get()
        self.result_notes = notes + more
        self.render_result()
        self.show_page(2)

    # --- result ----------------------------------------------------------------------
    def render_result(self):
        for child in self.question_area.winfo_children():
            child.destroy()
        self.question_area.configure(height=1)
        self.folder_btn.pack_forget()
        ready = self.candidate is not None
        for button in (self.save_btn, self.copy_btn, self.schema_btn):
            button.configure(state="normal" if ready else "disabled")
        blocked = self.project is not None and "decision_block" in self.project.notices
        self.detail_btn.configure(state="disabled" if blocked else "normal")
        self.rows_box.configure(state="disabled" if blocked or self.mode.get() == "機密構造保護" else "normal")
        self.chooser.pack_forget()
        self.show_blocked(blocked)
        if not ready:
            self.previews = []
            self.output_choice.configure(values=())
            self.output_choice.set("")
            self.render_output()
            self.headline.set("この表は出力できません" if blocked else "")
            self.summary.set(blocked_reason(self.project.decision_places) if blocked else "")
            return
        self.headline.set("ダミーデータができました")
        self.summary.set(self.summarize())
        self.output_choice.configure(values=[region_name(r) for r in self.project.regions])
        if self.output_choice.current() not in range(len(self.previews)):
            self.output_choice.current(0)
        question = self.question()
        if question and question.key != self.asked:  # Show the table in question once; the user may look elsewhere.
            keys = [r.key for r in self.project.regions]
            if question.place and question.place[0] in keys:
                self.output_choice.current(keys.index(question.place[0]))
        self.asked = question.key if question else None
        if len(self.previews) > 1:
            self.chooser.pack(fill="x", pady=self.theme.pad(10, 0), before=self.grid_area)
        self.render_question()
        self.render_output()

    def show_blocked(self, blocked):
        """Nothing can be made from this table: leave the reason and the way out, not dead controls."""
        parts = (self.choices, self.outputs, self.note_label, self.grid_area)
        for part in parts:
            part.pack_forget()
        self.restart_btn.configure(style="Primary.TButton" if blocked else "TButton")
        self.foot.pack_configure(side="top" if blocked else "bottom", pady=self.theme.pad(16 if blocked else 10, 0))
        if not blocked:
            self.choices.pack(side="right", anchor="n", before=self.words)
            self.outputs.pack(side="right", before=self.restart_btn)
            self.note_label.pack(side="bottom", anchor="w", pady=self.theme.pad(4, 0))
            self.grid_area.pack(fill="both", expand=True, pady=self.theme.pad(10, 0))

    def question(self):
        return next(iter(questions(self.project, self.answered)), None) if self.project and self.mode.get() != "機密構造保護" else None

    def summarize(self):
        kinds = [f["kind"] for _, r, _ in self.previews for f in r["fields"]]
        kept, formulas = kinds.count("retain"), kinds.count("formula")
        text = "中身をすべて、架空のデータに入れ替えました。" if not kept else f"{kept}列は元の値を残しています。ほかの列は、架空のデータに入れ替えました。"
        if formulas:
            text += "計算式は、元の式を残しています。"
        if self.mode.get() == "機密構造保護":
            text += "項目名や件数も一般化しています。"
        elif not self.headings:
            text += "見出しのない表として作りました。"
        else:
            hidden = sum(1 for r in self.project.regions for f in r.fields
                         if f.label and (rule := self.used.get((r.key, f.column))) and rule.kind != "remove" and not rule.approved_label)
            text += f"項目名は、{hidden}列分を隠しています。" if hidden else "項目名は元のままです。"
        notes = self.notes + [REMARKS[x] for x in self.project.remarks if x in REMARKS] + self.result_notes
        return text + ("\n" + "".join(notes[:4]) if notes else "")

    def render_question(self):
        left = [] if self.mode.get() == "機密構造保護" else questions(self.project, self.answered)
        if not left:
            return
        px, pad = self.theme.px, self.theme.pad
        q = left[0]
        card = self.card(self.question_area, (16, 10), ACCENT_LINE, ACCENT_SOFT)
        card.pack(fill="x")
        buttons = ttk.Frame(card, style="Soft.TFrame")
        buttons.pack(side="right", padx=pad(12, 0))
        for text, value in q.choices:
            ttk.Button(buttons, text=text, command=lambda v=value: self.reply(q, v)).pack(side="left", padx=pad(0, 8))
        ttk.Button(buttons, text="おまかせ", style="Soft.Quiet.TButton", command=self.skip_questions).pack(side="left")
        words = ttk.Frame(card, style="Soft.TFrame")
        words.pack(side="left", fill="x", expand=True)
        self.wrapping(ttk.Label(words, text=q.title, style="Soft.Strong.TLabel")).pack(anchor="w")
        detail = q.detail or "答えなくても、このまま使えます。"
        if len(left) > 1:
            detail += f"（ほか{len(left) - 1}件）"
        self.wrapping(ttk.Label(words, text=detail, style="Soft.Hint.TLabel")).pack(anchor="w")

    def reply(self, question, value):
        if self.working:
            return
        self.answered.add(question.key)
        if question.key[0] == "header" and not value and self.grid:
            cells = self.grid
            self.open_grid(lambda: cells, headings=False)
            return
        changed = answer(self.project, self.rules, question, value)
        if changed == self.rules:
            self.render_result()
            return
        self.rules = changed
        self.choose_sheet()
        self.regenerate()

    def skip_questions(self):
        self.answered |= {q.key for q in questions(self.project)}
        self.render_result()

    def render_output(self, event=None):
        view, px = self.output_table, self.theme.px
        view.delete(*view.get_children())
        self.columns = []
        i = self.output_choice.current()
        if not 0 <= i < len(self.previews):
            view.configure(columns=())
            self.preview_note.set("")
            return
        _, region, rows = self.previews[i]
        source = self.project.regions[i]
        protected = self.mode.get() == "機密構造保護"
        kept = [f for f in source.fields if self.used.get((source.key, f.column)) is None or self.used[(source.key, f.column)].kind != "remove"]
        self.columns = [None if protected else f for f in kept]
        question = self.question()
        asked = question.place[1] if question and len(question.place) > 1 and question.place[0] == source.key else None
        keys = [f"c{n}" for n in range(len(region["fields"]))]
        # The guess that the question is about carries a question mark.
        names = [kind_name(f["kind"], f["generator_parameters"]) + ("" if protected else " ▾" if x.column != asked else "？ ▾") for f, x in zip(region["fields"], kept)]
        view.configure(columns=keys)
        measure = tkfont.nametofont("TkDefaultFont").measure
        for n, (key, f) in enumerate(zip(keys, region["fields"])):
            label = " ".join(f["label"].split()) if self.headings else f"{n + 1}列目"
            if label.startswith("Field_"):
                label = "（項目名を隠しています）"
            texts = [label, names[n]] + [row[n] for row in rows[:12]]
            side = "e" if f["kind"] in ("number", "derived") else "w"
            view.heading(key, text=label, anchor=side)
            width = max(px(90), min(px(240), max(map(measure, texts)) + px(30)))
            view.column(key, width=width, minwidth=width, stretch=True, anchor=side)
        view.insert("", "end", tags=("kinds",), values=names)
        for row in rows:
            view.insert("", "end", values=row)
        place = next((n for n, x in enumerate(kept) if x.column == asked), None) if asked else None
        view.xview_moveto(0)
        if place is not None:
            view.after_idle(lambda: self.reveal(keys, place))
        note = f"全{region['rows']}行のうち、はじめの{len(rows)}行を表示しています。" if region["rows"] > len(rows) else f"全{region['rows']}行です。"
        self.preview_note.set(note + ("" if protected else "列を直したいときは、項目名か、その下の種類をクリックしてください。"))

    def reveal(self, keys, n):
        """Scroll sideways only as far as the column in question needs."""
        view = self.output_table
        if not view.winfo_ismapped() or tuple(view.cget("columns")) != tuple(keys):
            return
        widths = [view.column(k, "width") for k in keys]
        right = sum(widths[:n + 1])
        if right > view.winfo_width():
            view.xview_moveto((right - view.winfo_width() + self.theme.px(12)) / sum(widths))

    # --- column menu -----------------------------------------------------------------
    def column_at(self, event):
        view = self.output_table
        where = view.identify_region(event.x, event.y)
        if where == "heading" or (where == "cell" and view.identify_row(event.y) == next(iter(view.get_children()), None)):
            n = int(view.identify_column(event.x)[1:]) - 1
            return self.columns[n] if 0 <= n < len(self.columns) else None
        return None

    def column_click(self, event):
        f = None if self.working else self.column_at(event)
        if f:
            menu = self.column_menu(self.project.regions[self.output_choice.current()], f)
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

    def columns_menu(self):
        """The same choices without a mouse: first the column, then what goes into it."""
        r = self.project.regions[self.output_choice.current()]
        menu = tk.Menu(self.root, tearoff=False)
        for n, f in enumerate(self.columns, 1):
            menu.add_cascade(label=f"{n}　{short(f.label) if f.label else '項目名なし'}", menu=self.column_menu(r, f, menu))
        return menu

    def columns_key(self, event=None):
        if self.working or not self.project or not any(self.columns):
            return "break"
        menu, view = self.columns_menu(), self.output_table
        try:
            menu.tk_popup(view.winfo_rootx() + self.theme.px(8), view.winfo_rooty() + self.theme.px(8))
        finally:
            menu.grab_release()
        return "break"

    def column_menu(self, r, f, parent=None):
        rule = self.rule_of(r, f)
        menu = tk.Menu(parent or self.root, tearoff=False)
        menu.add_command(label="この列に入れるデータ", state="disabled")
        chosen = tk.StringVar(menu, rule.kind)
        menu.chosen = chosen
        kinds = list(MENU_KINDS) + (["formula"] if f.formula_template else []) + (["derived"] if f.derived and rule.approved_label else [])
        for kind in kinds + ([rule.kind] if rule.kind not in kinds else []):
            menu.add_radiobutton(label=KIND_NAMES[kind], variable=chosen, value=kind, command=lambda k=kind: self.set_kind(r, f, k))
        menu.add_separator()
        if f.label and self.headings:
            menu.add_command(label="項目名を隠す" if rule.approved_label else "項目名を残す", command=lambda: self.set_rule(r, f, replace(rule, approved_label=not rule.approved_label)))
        if len(self.columns) > 1:
            menu.add_command(label="この列を除く", command=lambda: self.set_kind(r, f, "remove"))
        menu.add_command(label="細かく設定する…", command=lambda: self.open_detail(r, f))
        return menu

    def set_kind(self, r, f, kind):
        rule = self.rule_of(r, f)
        if kind == rule.kind:
            return
        if self.approve_kind(r, f, kind):
            self.answered.add(("kind", r.key, f.column))
            if kind == "formula":
                self.rules = keep_formula(self.project, self.rules, (r.key, f.column))
                rule = self.rules[(r.key, f.column)]
            else:
                rule = rule_for(f, kind, rule.approved_label)
            self.set_rule(r, f, rule)
            if kind == "remove" and self.candidate:
                self.status.set("除いた列は、「細かい設定」で元に戻せます。")

    def set_rule(self, r, f, rule):
        self.rules[(r.key, f.column)] = rule
        self.choose_sheet()
        self.regenerate()

    def open_detail(self, r=None, f=None):
        self.status.set("")
        self.show_page(1)
        index = self.project.regions.index(r) if r else max(0, self.output_choice.current())
        self.sheets.selection_clear(0, "end")
        self.sheets.selection_set(index)
        self.choose_sheet()
        if f:
            self.table.selection_set(str(f.column))
            self.table.see(str(f.column))
            self.toggle_rules()

    # --- reminder --------------------------------------------------------------------
    def restore_reminder(self):
        self.hide_reminder = False
        try:
            export_preferences.set_hidden(False)
        except OSError:
            pass
        self.status.set("保存やコピーのときに、注意をまた表示します。")

    def sharing_help(self):
        self._sharing_dialog()

    def _sharing_dialog(self, saving=False, go="保存へ進む"):
        px, pad = self.theme.px, self.theme.pad
        d = self._dialog("AIなどで使うときの注意")
        frame = ttk.Frame(d, padding=px(20))
        frame.pack(fill="both", expand=True)
        wrap = min(px(480), self.root.winfo_screenwidth() - px(120))
        ttk.Label(frame, text="AIなどで使う前に、次の点をご確認ください。", style="Strong.TLabel", wraplength=wrap).pack(anchor="w", pady=pad(0, 10))
        for title, description, example in (
            ("通常の利用例", "個人情報などの値を架空化することで、機密性が低くなるもの", "一般的なアンケート・名簿・個人のデータ処理で使用する数式など"),
            ("値がダミーでも注意が必要な例", "項目名や数式自体が組織の秘密にかかわるもの", "社外秘の項目名・独自の原価計算・組織レベルの秘密にかかわる数式など"),
        ):
            bubble = self.card(frame, (14, 10), LINE)
            bubble.pack(fill="x", pady=pad(0, 8))
            for text, style in ((title, "Card.Strong.TLabel"), (description, "Card.Hint.TLabel"), (example, "Card.TLabel")):
                ttk.Label(bubble, text=text, style=style, wraplength=wrap - px(32)).pack(anchor="w", pady=pad(0, 2))
        ttk.Label(frame, text="共有の可否は、所属組織の規則等に基づいてご判断ください。", style="Hint.TLabel", wraplength=wrap).pack(anchor="w", pady=pad(2, 6))
        ok = []
        if saving:
            skip = tk.BooleanVar(d, False)
            ttk.Checkbutton(frame, text="次から表示しない", variable=skip).pack(anchor="w", pady=px(4))
            buttons = ttk.Frame(frame)
            buttons.pack(fill="x", pady=pad(8, 0))

            def confirm():
                if skip.get():
                    self.hide_reminder = True
                    try:
                        export_preferences.set_hidden(True)
                    except OSError:
                        pass
                ok.append(True)
                d.destroy()
            ttk.Button(buttons, text="キャンセル", command=d.destroy).pack(side="right")
            first = ttk.Button(buttons, text=go, style="Primary.TButton", command=confirm)
            first.pack(side="right", padx=px(8))
        else:
            first = ttk.Button(frame, text="閉じる", command=d.destroy)
            first.pack(anchor="e", pady=pad(8, 0))
        self._show(d, first)
        return bool(ok)

    def export_reminder(self, go="保存へ進む"):
        """The block applies whatever the reminder preference is."""
        try:
            ensure_exportable(self.project)
        except ForgeError as exc:
            messagebox.showerror("出力できません", explain(exc))
            return False
        return True if self.hide_reminder else self._sharing_dialog(True, go)

    # --- output ----------------------------------------------------------------------
    def save(self):
        self._save("ダミーデータ", ".xlsx", "Excelファイル", lambda path: save_candidate(self.candidate, path), "ダミーデータを保存しました。")

    def save_schema(self):
        self._save("ダミーデータの構造", ".json", "構造JSON", lambda path: write_new(path, json.dumps(self.report["output_schema"], ensure_ascii=False, indent=2).encode("utf-8")),
                   "構造JSONを保存しました。「その他」の「構造JSONから作る」で、同じ形の表をまた作れます。")

    def _save(self, name, suffix, kind, write, message):
        if self.candidate is None or self.working or not self.export_reminder():
            return
        while True:
            dest = filedialog.asksaveasfilename(title="保存", defaultextension=suffix, initialfile=name + suffix, filetypes=[(kind, "*" + suffix)], confirmoverwrite=False)
            if not dest:
                return
            try:
                write(Path(dest))
                break
            except FileExistsError:
                messagebox.showinfo("保存", "同じ名前のファイルがあります。上書きはしないので、別の名前にしてください。")
            except (OSError, ForgeError):
                messagebox.showerror("保存", "ここには保存できませんでした。別の場所か、別の名前を選んでください。")
        self.saved = Path(dest).parent
        self.folder_btn.pack(side="left", padx=self.theme.px(8))
        self.status.set(message)

    def open_folder(self):
        try:
            os.startfile(str(self.saved))
        except OSError:
            messagebox.showerror("保存先", "保存先を開けませんでした。")

    def copy_rows(self, index):
        """Cells of one table, moved so that it starts at A1. Heading rows are left out if we invented them."""
        title, region, _ = self.previews[index]
        columns = [f["column"] for f in region["fields"]]
        first = region["header_start"] + (0 if self.headings else region["header_depth"])
        last = region["header_start"] + region["header_depth"] + region["rows"] - 1
        book = load_workbook(io.BytesIO(self.candidate))
        try:
            sheet = book[title]
            rows = [[sheet.cell(r, c) for c in range(min(columns), max(columns) + 1)] for r in range(first, last + 1)]
            formulas = False
            for row in rows:
                for cell in row:
                    if cell.data_type == "f":
                        formulas = True
                        cell.value = Translator(cell.value, cell.coordinate).translate_formula(f"{get_column_letter(cell.column - min(columns) + 1)}{cell.row - first + 1}")
            return (*paste.for_clipboard(rows), formulas)
        finally:
            book.close()

    def copy(self):
        if self.candidate is None or self.working or not self.export_reminder("コピーする"):
            return
        index = self.output_choice.current()
        try:
            text, fragment, formulas = self.work("コピーしています…", lambda: self.copy_rows(index))
            paste.write_clipboard(text, fragment, self.root.winfo_id())
        except ForgeError as exc:
            messagebox.showinfo("コピー", explain(exc))
            return
        self.status.set(("表示中の表をコピーしました。" if len(self.previews) > 1 else "コピーしました。") + ("計算式があるので、新しいシートのA1セルに貼り付けてください。" if formulas else "Excelなどに貼り付けられます。"))


def read_previews(raw, report):
    """[(sheet title, region schema, first rows as display text)]"""
    found = []
    book = load_workbook(io.BytesIO(raw), read_only=True)
    try:
        for sheet in report["output_schema"]["sheets"]:
            for region in sheet["regions"]:
                columns = [f["column"] for f in region["fields"]]
                first = region["header_start"] + region["header_depth"]
                last = first + min(PREVIEW_ROWS, region["rows"]) - 1
                rows = []
                if last >= first:
                    for row in book[sheet["sheet_name"]].iter_rows(min_row=first, max_row=last, min_col=1, max_col=max(columns)):
                        rows.append([show(row[c - 1]) if c <= len(row) else "" for c in columns])
                found.append((sheet["sheet_name"], region, rows))
    finally:
        book.close()
    return found


def show(cell):
    value, fmt = cell.value, getattr(cell, "number_format", "General") or "General"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        places = len(fmt.split(".")[1].rstrip("%")) if "." in fmt else 0
        if fmt.endswith("%"):
            return f"{value:.{places}%}"
        if fmt != "General":
            return f"{value:,.{places}f}" if "," in fmt else f"{value:.{places}f}"
    return " ".join(paste._plain(value, fmt).split())


def main(ready_event=None):
    pending = None
    try:
        with update.AppMutex():
            root = tk.Tk()
            app = StudioApp(root)
            root.protocol("WM_DELETE_WINDOW", app.close)
            if ready_event:
                root.after_idle(lambda: signal_ready(ready_event))
            root.mainloop()
            pending = app.pending_update
    except update.UpdateError:
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo("Sheet Forge", "Sheet Forgeはすでに起動しています。タスクバーから開いてください。")
        root.destroy()
        return
    if pending:
        try:
            update.launch_staged(pending)
        except Exception:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("更新", "インストーラーを開始できませんでした。いまの版はそのまま使えます。")
            root.destroy()


if __name__ == "__main__":
    main()
