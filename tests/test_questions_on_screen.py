"""The question, the table on screen and the way out belong together."""
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from openpyxl import Workbook
from sheet_forge import update, update_actions
from sheet_forge.fixture import create
from sheet_forge.gui import StudioApp
from sheet_forge.plan import kind_name
from sheet_forge.privacy import build_protected
from sheet_forge.version import CHANNEL, NAME, VERSION
from tools.build_files import details


class QuestionTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.app = StudioApp(self.root)

    def second_row(self):
        view = self.app.output_table
        return view.item(view.get_children()[0], "values")

    def test_table_in_question_is_shown_and_marked(self):
        path = self.folder / "synthetic.xlsx"
        create(path)
        self.app.open_project(path)
        question = self.app.question()
        self.assertEqual(question.key, ("formula",))
        self.assertEqual(self.app.output_choice.current(), [r.key for r in self.app.project.regions].index(question.place[0]))
        self.assertEqual(sum("？" in v for v in self.second_row()), 1)
        # Looking elsewhere is respected while the same question stays open.
        self.app.output_choice.current(0)
        self.app.regenerate()
        self.assertEqual(self.app.output_choice.current(), 0)
        self.app.skip_questions()
        self.assertFalse(any("？" in v for v in self.second_row()))

    def test_protected_mode_shows_what_it_does_and_ends_with_the_table(self):
        path = self.folder / "synthetic.xlsx"
        create(path)
        app = self.app
        app.open_project(path)
        app.status.set("ダミーデータを保存しました。")
        app.open_detail()
        self.assertEqual(app.status.get(), "")
        app.mode.set("機密構造保護")
        app.change_mode()
        rows = [app.table.item(i, "values") for i in app.table.get_children()]
        self.assertEqual({v[4] for v in rows}, {"隠す"})
        shown = [v[2] for v in rows]
        _, report = build_protected(app.project)
        made = [r for s in report["output_schema"]["sheets"] for r in s["regions"]][app.project.regions.index(app.active)]
        self.assertEqual(shown, [kind_name(f["kind"], ("",)) for f in made["fields"]])
        self.assertTrue({"日付", "数値"} & set(shown))
        self.assertEqual(str(app.edit_columns_btn.cget("state")), "disabled")
        app.mode.set("標準")
        app.change_mode()
        self.assertIn("残す", {app.table.item(i, "values")[4] for i in app.table.get_children()})
        app.mode.set("機密構造保護")
        app.change_mode()
        app.reset()
        app.open_project(path)
        self.assertEqual((str(app.edit_columns_btn.cget("state")), bool(app.edit_hint.get())), ("normal", True))

    def test_only_an_evaluation_build_says_so(self):
        """Dropping these notices was the owner's decision (2027-01-01), so it is written here as well."""
        def texts(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "TLabel":
                    yield str(child.cget("text"))
                yield from texts(child)
        self.assertEqual((CHANNEL, NAME), ("stable", "Dummy Table Maker"))
        self.assertEqual(self.root.title(), f"Dummy Table Maker {VERSION}")
        menu = self.app.menu
        entries = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) != "separator"]
        self.assertIn(f"バージョン {VERSION}", entries)
        shown = [*texts(self.root), *entries]
        self.assertIn("Dummy Table Maker", shown)
        self.assertFalse([t for t in shown if "評価版" in t or "Sheet Forge" in t])
        other = tk.Tk()
        self.addCleanup(other.destroy)
        other.withdraw()
        with patch("sheet_forge.gui.EVALUATION", True), patch("sheet_forge.gui.SUFFIX", "（評価版）"):
            StudioApp(other)
        self.assertIn("（評価版）", other.title())
        self.assertTrue(any("架空の表でお試しください" in t for t in texts(other)))

    def test_blocked_table_offers_only_the_way_out(self):
        path = self.folder / "blocked.xlsx"
        book = Workbook()
        book.active.append(["合否判定", "番号"])
        book.active.append(["Synthetic", 1])
        book.save(path)
        self.app.open_project(path)
        for part in (self.app.choices, self.app.outputs, self.app.grid_area):
            self.assertEqual(part.winfo_manager(), "")
        self.assertEqual(self.app.restart_btn.winfo_manager(), "pack")
        good = self.folder / "synthetic.xlsx"
        create(good)
        self.app.reset()
        self.app.open_project(good)
        for part in (self.app.choices, self.app.outputs, self.app.grid_area):
            self.assertEqual(part.winfo_manager(), "pack")


class UpdateRetryTests(unittest.TestCase):
    def test_one_failure_is_retried_and_two_are_reported(self):
        for failures, ok in ((0, True), (1, True), (2, False)):
            calls = []

            def call():
                calls.append(1)
                if len(calls) <= failures:
                    raise OSError("dropped")
                return "done"
            with patch.object(update_actions.time, "sleep"):
                if ok:
                    self.assertEqual(update_actions.twice(call), "done")
                else:
                    self.assertRaises(OSError, update_actions.twice, call)
            self.assertEqual(len(calls), min(failures + 1, 2))


    def test_full_drive_is_named_and_not_retried(self):
        size = 19 * 2**20
        for free, ok in ((size * 3 + 32 * 2**20, True), (size * 3 + 32 * 2**20 - 1, False)):
            with patch.object(update.shutil, "disk_usage", return_value=SimpleNamespace(free=free)):
                if ok:
                    update.require_space(".", size)
                    continue
                calls = []

                def call():
                    calls.append(1)
                    update.require_space(".", size)
                with self.assertRaises(update.SpaceError) as caught:
                    update_actions.twice(call)
                self.assertEqual(len(calls), 1)
                with patch.object(update, "inbox", return_value=Path("C:/x")):
                    text = update_actions.reason(caught.exception, "other")
                self.assertIn("空きが足りません。89MB以上", text)
        self.assertEqual(update_actions.reason(OSError(), "other"), "other")


class DetailsTests(unittest.TestCase):
    def test_version_resource_names_the_product_and_version(self):
        text = details("SheetForge", "1.2.3")
        for part in ("filevers=(1, 2, 3, 0)", "'ProductName', 'Dummy Table Maker'", "'ProductVersion', '1.2.3'", "'SheetForge.exe'"):
            self.assertIn(part, text)
