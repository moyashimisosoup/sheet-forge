"""Ordinary rosters and questionnaires must finish without any setting."""
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path
from openpyxl import Workbook, load_workbook
from sheet_forge.core import ForgeError, MAX_LABEL
from sheet_forge.inference import _text, classify, simple_format, formula_kind
from sheet_forge.core import SAFE_FORMATS
from sheet_forge.layout import header_doubt
from sheet_forge.plan import answer, default_rules, finish, questions
from sheet_forge.studio import Rule, build, load_project, scan_layouts
from tests import helpers as h


class FakeCell:
    def __init__(self, value):
        self.value = value
        self.data_type = "f" if isinstance(value, str) and value.startswith("=") else "s"
        self.number_format = "General"


def kind(label, *values):
    return classify(label, [FakeCell(v) for v in values])


class DefaultFlow(unittest.TestCase):
    def run_default(self, fill, rows=10):
        project = load_project(h.book(self, fill), auto=True)
        raw, report, rules, notes = finish(project, rows, default_rules(project))
        w = load_workbook(io.BytesIO(raw))
        self.addCleanup(w.close)
        return project, report, w, notes

    def test_roster_and_survey_finish_without_settings(self):
        for fill in (h.roster, h.survey, h.two_classes, h.captioned, h.invoice, h.stacked):
            with self.subTest(fill.__name__):
                project, _, _, _ = self.run_default(fill)
                self.assertFalse(any(q.key[0] in ("header", "risky", "kind") for q in questions(project)))

    def test_serial_numbers_and_heading(self):
        _, _, w, _ = self.run_default(h.roster, 3)
        self.assertEqual([c.value for c in w.active["A"]], ["出席番号", 1, 2, 3])

    def test_short_ids_avoid_their_own_column(self):
        project, _, w, _ = self.run_default(h.two_classes, 40)
        used = {c.value for c in w.active["A"][1:]}
        self.assertEqual(len(used), 40)
        self.assertFalse(used & set(range(1, 41)))

    def test_words_shared_with_another_sheet_do_not_stop(self):
        _, _, w, notes = self.run_default(h.survey)
        self.assertEqual(w.worksheets[0]["B1"].value, "性別")
        self.assertEqual(notes, [])

    def test_heading_repeated_in_its_own_body_is_hidden_not_exported(self):
        def fill(w):
            for row in (["氏名", "備考", "点数"], ["架名", "氏名", 1], ["架名2", "x", 2]):
                w.active.append(row)
        _, _, w, notes = self.run_default(fill)
        self.assertEqual(w.active["A1"].value, "Field_001")
        self.assertTrue(notes)

    def test_caption_and_total_are_left_out(self):
        project, _, w, _ = self.run_default(h.captioned)
        self.assertEqual([f.kind for f in project.regions[0].fields], ["name", "email", "date"])
        self.assertIn("caption", project.remarks)
        self.assertNotIn("架空イベント参加者一覧", str([c.value for row in w.active for c in row]))
        project, _, _, _ = self.run_default(h.invoice)
        self.assertEqual(project.regions[0].bottom, 6)
        self.assertEqual(project.regions[0].fields[3].kind, "number")
        self.assertIsNotNone(project.regions[0].fields[3].formula_template)

    def test_lower_table_moves_down(self):
        _, report, w, notes = self.run_default(h.stacked)
        self.assertEqual(report["generated_rows"], [10, 10])
        self.assertEqual(w.active["A13"].value, "部門")
        self.assertEqual(len(notes), 1)

    def test_merges_inside_data_are_reported(self):
        def fill(w):
            s = w.active
            for row in (["班", "氏名"], ["1班", "架名1"], [None, "架名2"], ["2班", "架名3"]):
                s.append(row)
            s.merge_cells("A2:A3")
        path = h.book(self, fill)
        self.assertIn("data_merges", load_project(path, auto=True).remarks)
        with self.assertRaises(ForgeError):
            load_project(path)

    def test_blank_row_inside_a_list_does_not_expose_a_record_as_heading(self):
        def fill(w):
            for row in (["氏名", "点数"], ["架名1", 5], ["架名2", 6], [], ["架名3", 7], ["架名4", 8]):
                w.active.append(row)
        project, _, w, _ = self.run_default(fill)
        self.assertEqual(len(project.regions), 1)
        self.assertNotIn("架名3", str([c.value for row in w.active for c in row]))

    def test_rest_of_a_table_after_a_blank_row_keeps_its_first_value_hidden(self):
        # Found by the random sweep: a leftover fragment used to show its first value as a heading.
        def fill(w):
            s = w.active
            s.append(["氏名", "点数"])
            for i in range(4):
                s.append([f"架名{i}", 50 + i])
            s.append([])
            s.append(["架名残", 61])
            for i in range(4):
                s.append([70 + i, 80 + i])
        p = load_project(h.book(self, fill), auto=True)
        raw, *_ = finish(p, 10, default_rules(p))
        shown = [c.value for row in load_workbook(io.BytesIO(raw)).active.iter_rows() for c in row]
        self.assertNotIn("架名残", shown)
        self.assertIn("氏名", shown)

    def test_long_and_multiline_headings(self):
        question = "今回の架空イベントについて、" + "感想をお書きください。" * 20
        self.assertLess(len(question), MAX_LABEL)
        def fill(w):
            w.active.append([question, "氏名\n(漢字)"])
            w.active.append(["よい", "架名"])
        _, _, w, _ = self.run_default(fill)
        self.assertEqual([w.active["A1"].value, w.active["B1"].value], [question, "氏名\n(漢字)"])

    def test_too_long_heading_is_hidden(self):
        def fill(w):
            w.active.append(["氏名", "感想" * MAX_LABEL])
            w.active.append(["架名", "よい"])
        _, _, w, notes = self.run_default(fill)
        self.assertEqual(w.active["B1"].value, "Field_002")
        self.assertEqual(len(notes), 1)

    def test_own_output_can_be_read_again(self):
        _, _, w, _ = self.run_default(h.captioned)
        self.assertEqual(w.properties.creator, "Dummy Table Maker")
        path = h.book(self, lambda _: None).with_name("again.xlsx")
        for creator in ("Sheet Forge", "Dummy Table Maker"):  # Files made before the new name count as well.
            w.properties.creator = creator
            w.save(path)
            project = load_project(path, auto=True)
            self.assertIn("own_output", project.remarks)
        raw, _, _, _ = finish(project, 10, default_rules(project))
        self.assertTrue(raw)

    def test_many_merges_do_not_crash_proposals(self):
        def fill(w):
            for i in range(1, 1100):
                w.active.cell(i, 1, f"v{i}")
                w.active.merge_cells(start_row=i, end_row=i, start_column=1, end_column=2)
        self.assertEqual(len(scan_layouts(h.book(self, fill), proposals=True)[0][2]), 1)

    def test_formula_answer_is_the_approval(self):
        project = load_project(h.book(self, h.invoice), auto=True)
        rules = default_rules(project)
        question = next(q for q in questions(project) if q.key == ("formula",))
        self.assertIn("=B2*C2", question.detail)
        raw, _, _, _ = finish(project, 3, answer(project, rules, question, True))
        w = load_workbook(io.BytesIO(raw))
        self.addCleanup(w.close)
        self.assertEqual(w.active["D4"].value, "=B4*C4")

    def test_validation_list_does_not_replace_formula_template(self):
        from openpyxl.worksheet.datavalidation import DataValidation
        def fill(w):
            h.invoice(w)
            rule = DataValidation(type="list", formula1='"架空甲,架空乙"')
            w.active.add_data_validation(rule)
            rule.add("A2:A6")
        fields = load_project(h.book(self, fill), auto=True).regions[0].fields
        self.assertEqual([f.formula_template is not None for f in fields], [False, False, False, True])

    def test_internal_headings_start_hidden(self):
        def fill(w):
            w.active.append(["品名", "原価率", "社外秘ランク"])
            w.active.append(["架品", 0.4, "A"])
        project, _, w, _ = self.run_default(fill)
        self.assertEqual([c.value for c in w.active[1]], ["品名", "Field_002", "Field_003"])
        question = questions(project)[0]
        self.assertEqual(question.key, ("risky",))
        raw, _, _, _ = finish(project, 1, answer(project, default_rules(project), question, True))
        shown = load_workbook(io.BytesIO(raw))
        self.addCleanup(shown.close)
        self.assertEqual(shown.active["B1"].value, "原価率")

    def test_offset_only_moves_generated_values(self):
        project = load_project(h.book(self, h.captioned), auto=True)
        with self.assertRaises(ForgeError):
            build(project, 1, {(project.regions[0].key, 1): Rule("name", offset=9000)})


class Inference(unittest.TestCase):
    def test_heading_words_need_agreeing_values(self):
        self.assertEqual(kind("メールの受信希望", *["はい", "いいえ"] * 4)[0], "category")
        self.assertEqual(kind("カナダ滞在歴", "なし", "2年", "半年")[0], "text")
        self.assertEqual(kind("Video", "見た", "まだ見ていない")[0], "text")
        self.assertEqual(kind("hotel", "架空の宿", "見本の宿")[0], "text")
        self.assertEqual(kind("会員ID", "A-1", "B-22")[0], "id")
        self.assertEqual(kind("区分", 1, 2, 1)[0], "number")

    def test_clear_cases_are_not_asked(self):
        for label, values, expected in (("連絡先", ["09000001111", "09000002222"], "phone"), ("保護者", ["架空花子", "架空次郎"], "name"),
                                        ("自宅", ["090-0000-1111", "090-0000-2222"], "phone"), ("宛先", ["a@example.invalid"], "email"), ("No.", [1, 2, 3], "serial")):
            self.assertEqual(kind(label, *values), (expected, ()), label)

    def test_unclear_cases_are_asked(self):
        for label, values, expected in (("担当", ["架空花子", "架空次郎"], ("name", "text")), ("会員", ["09000001111", "09000002222"], ("phone", "id")),
                                        ("会員", [123456, 123499, 123470], ("id", "number")), ("控え", ["123-4567", "234-5678"], ("postal", "id"))):
            self.assertEqual(kind(label, *values)[1], expected, label)

    def test_formulas_have_a_type(self):
        self.assertEqual(formula_kind(["=SUM(A1:A9)"]), "number")
        self.assertEqual(formula_kind(['=IF(A1>3,"多","少")']), "text")
        self.assertEqual(formula_kind(["=TODAY()"]), "date")

    def test_formats_never_carry_source_text(self):
        for fmt, expected in (("mm-dd-yy", "yyyy/mm/dd"), ('yyyy"年"m"月"d"日"', "yyyy/mm/dd"), ('"¥"#,##0;[Red]"¥"-#,##0', "#,##0"),
                              ('"SECRET"0', "0"), ('"SECRET"', "General"), ("[$-411]ggge\"年\"m\"月\"d\"日\"", "yyyy/mm/dd"), ("0.000000", "0.000")):
            result = simple_format(fmt, SAFE_FORMATS)
            self.assertEqual(result, expected, fmt)
            self.assertIn(result, SAFE_FORMATS)

    def test_first_row_that_may_be_a_person(self):
        for heads, bodies in ((["金子花"], [["春日翔", "架名三"]]), (["春日"], [["真名"]]), (["架空花子", "参加希望です"], [["架空次郎"], ["欠席"]]),
                              (["架空花子", 45], [["架空次郎"], [50]]), (["K-001", "架空花子"], [["K-002"], ["架空次郎"]]),
                              (["架空花子", date(2001, 1, 1)], [["架空次郎"], [date(2002, 2, 2)]])):
            self.assertTrue(header_doubt(heads, bodies), heads)
        for heads, bodies in ((["氏名", "備考"], [["a"], ["b"]]), (["氏名", 1, 2, 3], [["a"], ["○"], ["×"], ["○"]]), (["品名", "色", "在庫"], [["a"], ["赤"], [3]])):
            self.assertFalse(header_doubt(heads, bodies), heads)


class RepeatedValueTests(unittest.TestCase):
    def test_a_clear_heading_wins_when_few_values_repeat(self):
        for label, values, expected in (
                ("氏名", ["見本 太郎", "見本 花子"] * 4, "name"), ("フリガナ", ["ミホン タロウ"] * 8, "kana"),
                ("住所", ["甲乙県仮置市1-2"] * 6, "address"), ("住所", ["仮置市中央1-2", "仮置市中央3-4"] * 3, "address"),
                ("氏名", ["あり", "なし"] * 4, "category"), ("フリガナ", ["あり", "なし"] * 4, "category"),
                ("住所", ["市内", "市外"] * 4, "category"), ("住所", ["同じ", "別"] * 4, "category")):
            with self.subTest(label=label, value=values[0]):
                self.assertEqual(_text(label, values, "")[0], expected)

    def test_readings_that_look_like_our_own_do_not_stop_the_table(self):
        w = Workbook()
        w.active.append(["氏名", "フリガナ"])
        for i in range(8):
            w.active.append([("見本 太郎", "架空 花子")[i % 2], ("ミホン タロウ", "カクウ ハナコ")[i % 2]])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.xlsx"
            w.save(path)
            project = load_project(path, auto=True)
        raw, _, _, _ = finish(project, 10, default_rules(project))
        cells = [str(c) for row in load_workbook(io.BytesIO(raw)).active.iter_rows(values_only=True) for c in row]
        self.assertFalse({"見本 太郎", "架空 花子"} & set(cells))
        for source in ("ミホン タロウ", "カクウ ハナコ"):  # Long enough for the residue check to look inside a cell.
            self.assertFalse([c for c in cells if source in c])


if __name__ == "__main__":
    unittest.main()
