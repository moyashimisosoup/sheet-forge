"""Packaged GUI self test. Synthetic input only, no network, no clipboard, no visible window."""
import io
import json
import tempfile
import tkinter as tk
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from openpyxl import Workbook, load_workbook
from . import paste
from .core import ForgeError
from .feed import Candidate
from .gui import StudioApp
from .plan import KIND_NAMES
from .privacy import build_protected

CANARY = "SyntheticInputCanary"


def check(condition, step):
    # Not ``assert``: the packaged program may be optimised.
    if not condition:
        raise RuntimeError("Self test: " + step)


@contextmanager
def answers(yes=True):
    """No dialog may block an unattended run. Yields the texts that would have been shown."""
    shown = []

    def note(title, text="", **_):
        shown.append(text)

    def ask(title, text="", **_):
        shown.append(text)
        return yes
    with patch("tkinter.messagebox.showinfo", note), patch("tkinter.messagebox.showerror", note), \
            patch("tkinter.messagebox.showwarning", note), patch("tkinter.messagebox.askyesno", ask):
        yield shown


def cells(app):
    """Every cell value of the current result."""
    book = load_workbook(io.BytesIO(app.candidate))
    try:
        return [c.value for s in book.worksheets for row in s.iter_rows() for c in row if c.value is not None]
    finally:
        book.close()


def widgets(widget):
    for child in widget.winfo_children():
        yield child
        yield from widgets(child)


def texts(widget):
    return [str(w.cget("text")) for w in widgets(widget) if w.winfo_class() in ("TLabel", "TButton", "TCheckbutton")]


def press(widget, text):
    next(w for w in widgets(widget) if w.winfo_class() in ("TButton", "TCheckbutton") and w.cget("text") == text).invoke()


def books(folder):
    simple = folder / "simple.xlsx"
    w = Workbook()
    w.active["B3"], w.active["C3"], w.active["B4"], w.active["C4"] = "氏名", "管理ID", CANARY, "ZZ-0007"
    w.save(simple)
    w.close()
    multi = folder / "multi.xlsx"
    w = Workbook()
    s = w.active
    for place, value in {"A1": "管理ID", "A2": "ZZ-1001", "A3": "ZZ-1002", "C1": "区分", "C2": CANARY + "1", "C3": CANARY + "2", "A6": "備考", "A7": CANARY}.items():
        s[place] = value
    w.save(multi)
    w.close()
    blocked = folder / "blocked.xlsx"
    w = Workbook()
    w.active.append(["合否判定", "番号"])
    w.active.append(["Synthetic", 1])
    w.save(blocked)
    w.close()
    return simple, multi, blocked


def paste_flow(app):
    Cell = paste.Cell
    rows = [[Cell("会員番号"), Cell("氏名"), Cell("数量"), Cell("単価"), Cell("計")]]
    rows += [[Cell(f"ZZ-{i:04d}"), Cell(f"{CANARY}{i}"), Cell(i + 2), Cell(i * 20), Cell(f"=C{i + 1}*D{i + 1}", formula=True)] for i in range(1, 7)]
    check([app.work("", lambda n=n: n) for n in range(20)] == list(range(20)), "quick background jobs return")
    with answers() as shown:
        app.open_grid(lambda: (rows, []))
        check(app.page == 2 and app.candidate and not shown, "paste reaches the result without a dialog")
        check(not any(CANARY in str(v) for v in cells(app)), "no source text in the result")
        check(cells(app)[:5] == ["会員番号", "氏名", "数量", "単価", "計"], "headings kept")
        check(any("計算式も残しますか" in t for t in texts(app.question_area)), "one question is offered")
        press(app.question_area, "計算式を残す")
        check("=C2*D2" in cells(app) and not texts(app.question_area), "answer applied")
        text, fragment, formulas = app.copy_rows(0)
        check(formulas and "=C2*D2" in text and CANARY not in text + fragment and text.startswith("会員番号\t"), "copy content")
        r, f = app.project.regions[0], app.project.regions[0].fields[1]
        app.column_menu(r, f).destroy()
        menu = app.columns_menu()
        check(menu.index("end") == len(app.columns) - 1, "columns by keyboard")
        menu.destroy()
        app.set_kind(r, f, "remove")
        check("氏名" not in cells(app), "column removed")
        app.rows.set("30")
        app.rows_changed()
        check(app.report["generated_rows"] == [30], "row count")
        app.rows.set("100000")
        app.rows_changed()
        check(app.rows.get() == "30" and shown, "row limit explained")
        # A first row that could be a record stays hidden, and "no" rebuilds without headings.
        app.open_grid(lambda: ([[Cell(f"{CANARY}{i}"), Cell("東"), Cell(f"第{i}")] for i in range(5)], []))
        check(app.candidate and not any(CANARY in str(v) for v in cells(app)), "possible record hidden")
        press(app.question_area, "いいえ、データです")
        check(not app.headings and "項目1" not in app.copy_rows(0)[0], "copy without invented headings")
        app.try_sample()
        check(app.page == 2 and app.candidate, "sample table")
        app.reset()
        check(app.page == 0 and app.grid is None and app.project is None and not app.output_table.get_children(), "reset forgets the source")


def file_flow(app, folder, simple, multi):
    with answers() as shown:
        app.open_project(simple)
        check(app.page == 2 and not shown, "file reaches the result")
        app.hide_reminder = True
        dest = folder / "saved.xlsx"
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(dest)):
            app.save()
        book = load_workbook(dest)
        check(book.active["B3"].value == "氏名" and book.active["C4"].value == "AA-0000", "saved workbook")
        book.close()
        before = dest.read_bytes()
        with patch("tkinter.filedialog.asksaveasfilename", side_effect=[str(dest), ""]):
            app.save()
        check(dest.read_bytes() == before and "同じ名前" in shown[-1], "never overwrites")
        json_path = folder / "structure.json"
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(json_path)):
            app.save_schema()
        check(CANARY not in json_path.read_text(encoding="utf-8"), "no source text in the structure file")
        original = cells(app)
        app.open_schema(json_path)
        check(app.page == 2 and app.path is None and app.rows.get() == app.SAME and str(app.edit_layout_btn.cget("state")) == "disabled", "structure file opened")
        check(cells(app) == original, "structure file reproduces the workbook")
        json_path.write_text(json.dumps({"schema_version": 2}), encoding="utf-8")
        app.open_schema(json_path)
        check("構造JSON" in shown[-1], "damaged structure file explained")
        old = folder / "old.xlsx"
        old.write_bytes(b"\xd0\xcf\x11\xe0" + bytes(64))
        app.open_project(old)
        check("パスワード" in shown[-1], "protected file explained")

        app.open_project(multi)
        check(len(app.previews) == 3 and app.chooser.winfo_manager(), "three tables")
        app.open_detail()
        app.sheets.selection_clear(0, "end")
        app.sheets.selection_set(1)
        app.choose_sheet()
        check(CANARY not in str([app.source_table.item(i, "values") for i in app.source_table.get_children()]), "source masked")
        app.show_source.set(True)
        app.render_source()
        check(CANARY in str([app.source_table.item(i, "values") for i in app.source_table.get_children()]), "source shown on request")
        app.region_count.set("4")
        app.apply_region_count()
        key = (app.active.key, app.active.fields[0].column)
        for kind, given, kept in (("数値", "1,5,0", "1,5,0"), ("時刻", "1,5,0", ""), ("時刻", "09:00,17:30", "09:00,17:30"), ("氏名", "09:00,17:30", "")):
            app.kind.set(kind)
            app.parameters.set(given)
            check(app.apply() and app.rules[key].parameters == kept, "a range stays with its kind")
        app.kind.set(KIND_NAMES["category"])
        app.category_count.set("4")
        check(app.apply(), "column rule")
        app.rows.set(app.SAME)
        app.leave_detail()
        check(app.page == 2 and app.report["generated_rows"] == [2, 4, 1], "rows per table")
        app.output_choice.current(1)
        app.render_output()
        check("Group-4" in str([app.output_table.item(i, "values") for i in app.output_table.get_children()]), "preview of the chosen table")
        app.open_detail()
        app.table.selection_set(app.table.get_children())
        app.batch_labels(False)
        check(not any(app.rules[(app.active.key, f.column)].approved_label for f in app.active.fields), "headings hidden")
        app.kind.set(KIND_NAMES["retain"])
        check(not app.apply(), "keeping source values needs the custom mode")
        app.mode.set("カスタム")
        app.change_mode()
        with answers(yes=False):
            check(not app.apply(), "keeping source values needs approval")
        app.mode.set("機密構造保護")
        app.change_mode()
        app.leave_detail()
        check(app.report["generated_rows"] == [10, 10, 10] and "管理ID" not in cells(app), "structure protected")
        app.reset()
        check(not app.show_source.get() and not app.source_table.get_children() and app.mode.get() == "標準", "settings reset")


def reminder_flow(app, simple, blocked):
    with answers() as shown:
        app.open_project(simple)
        app.hide_reminder = False

        def inspect(button, skip=False):
            def wait(dialog, window=None):
                found = texts(dialog)
                check("通常の利用例" in found and "値がダミーでも注意が必要な例" in found, "both examples shown")
                check(any("ご自身の責任で" in t for t in found), "responsibility stated")
                check(not any("合否" in t or "入学" in t for t in found), "neutral wording")
                if skip:
                    press(dialog, "次から表示しない")
                press(dialog, button)
            return patch.object(tk.Toplevel, "wait_window", wait)
        with inspect("キャンセル"), patch("tkinter.filedialog.asksaveasfilename") as chooser:
            app.save()
            check(not chooser.called, "cancel stops saving")
        with patch("sheet_forge.paste.write_clipboard") as board:
            with inspect("キャンセル"):
                app.copy()
            check(not board.called, "cancel stops copying")
            with inspect("コピーする"):
                app.copy()
            check(board.called, "copy continues")
        with inspect("閉じる"):
            app.sharing_help()
        with inspect("保存へ進む", True), patch("sheet_forge.export_preferences.set_hidden") as preference:
            check(app.export_reminder(), "continue")
            preference.assert_called_once_with(True)
        check(app.hide_reminder and app.export_reminder(), "reminder hidden")
        # Hiding the reminder never opens the way for a blocked workbook.
        app.open_project(blocked)
        check(app.page == 2 and app.candidate is None and str(app.save_btn.cget("state")) == "disabled", "blocked workbook")
        check(not app.export_reminder() and app.headline.get() == "この表は出力できません" and "のA1" in app.summary.get(), "blocked reason")
        with patch("sheet_forge.paste.write_clipboard") as board:
            app.copy()
            app.save()
            check(not board.called, "blocked copy")
        app.mode.set("機密構造保護")
        app.regenerate()
        check(app.candidate is None, "blocked in every mode")
        try:
            build_protected(app.project)
            check(False, "blocked in the generator")
        except ForgeError:
            pass
        with patch("sheet_forge.export_preferences.set_hidden") as preference:
            app.restore_reminder()
            preference.assert_called_once_with(False)
        check(not app.hide_reminder and shown, "reminder restored")
        app.reset()


def update_flow(app, simple):
    offer = Candidate("0.1.99", 2000, "a" * 64)
    with answers(), patch("webbrowser.open", return_value=True) as browser, patch("sheet_forge.feed.download") as download:
        app.open_evaluation_page(offer.page)
        check(browser.call_count == 1, "distribution page")
        app.open_project(simple)
        app.open_evaluation_page()
        app.download_evaluation(offer)
        check(browser.call_count == 1 and not download.called, "no update traffic while a table is open")
        app.reset()


def run():
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        simple, multi, blocked = books(folder)
        root = tk.Tk()
        root.withdraw()
        try:
            app = StudioApp(root)

            def fail(kind, error, trace):
                raise error
            root.report_callback_exception = fail
            paste_flow(app)
            file_flow(app, folder, simple, multi)
            reminder_flow(app, simple, blocked)
            update_flow(app, simple)
        finally:
            root.destroy()
