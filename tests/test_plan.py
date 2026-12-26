"""Automatic decisions that make the default result useful, checked with invented tables."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from openpyxl import load_workbook
from openpyxl.comments import Comment
from sheet_forge.core import ForgeError
from sheet_forge.messages import blocked_reason
from sheet_forge import paste
from sheet_forge.plan import answer, default_rules, finish, questions
from sheet_forge.schema_import import load_schema
from sheet_forge.studio import load_project
from tests import helpers as h


def project(*rows):
    return paste.project_from_grid([[None if x is None else x if isinstance(x, paste.Cell) else paste.Cell(x) for x in row] for row in rows])


class NumberTests(unittest.TestCase):
    def setUp(self):
        money = lambda n: paste.Cell(n, "#,##0")
        self.p = project(["氏名", "年齢", "金額", "国語", "数学"], *([f"架名{i}", 200 + i, money(7_000_000 + i), 300 + i, 400 + i] for i in range(8)))

    def test_ranges_follow_the_heading_not_the_values(self):
        raw, report, _, _ = finish(self.p, 30, default_rules(self.p))
        rows = list(load_workbook(io.BytesIO(raw)).active.iter_rows(min_row=2, values_only=True))
        self.assertTrue(all(18 <= r[1] <= 79 and 1000 <= r[2] <= 98000 and 0 <= r[3] <= 100 for r in rows))
        self.assertNotEqual([r[3] for r in rows], [r[4] for r in rows])
        self.assertEqual("#,##0", report["output_schema"]["sheets"][0]["fields"][2]["number_format"])

    def test_hidden_heading_gives_no_range(self):
        rules = default_rules(self.p, keep=False)
        self.assertTrue(all(not r.parameters for r in rules.values()))

    def test_structure_json_reproduces_the_same_workbook(self):
        raw, report, _, _ = finish(self.p, 10, default_rules(self.p))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "s.json"
            path.write_text(json.dumps(report["output_schema"]), encoding="utf-8")
            again = load_schema(path)
        raw2, *_ = finish(again.project, None, again.rules, again.sheets)
        first, second = (list(load_workbook(io.BytesIO(x)).active.values) for x in (raw, raw2))
        self.assertEqual(first, second)


class BlockedTests(unittest.TestCase):
    def test_places_are_named_on_screen_and_never_exported(self):
        def fill(w):
            s = w.active
            s.title = "一覧"
            s.append(["番号", "備考"])
            s.append([1, "zq合否結果は架空"])
            s["A2"].comment = Comment("入学選考", "x")
            w.create_sheet("合否判定").sheet_state = "hidden"
        p = load_project(h.book(self, fill), auto=True)
        self.assertEqual(p.decision_places, ("シート「一覧」のA2のコメント", "シート「一覧」のB2", "シート「合否判定」（非表示）の名前"))
        text = blocked_reason(p.decision_places)
        self.assertIn("シート「一覧」のB2", text)
        self.assertNotIn("zq", text)
        self.assertNotIn("一覧", repr(p))
        with self.assertRaises(ForgeError):
            finish(p, 5, default_rules(p))
        self.assertIn("など、5か所", blocked_reason(tuple("abcde")))

    def test_ordinary_tables_have_no_places(self):
        p = load_project(h.book(self, lambda w: [w.active.append(r) for r in (["氏名", "点数"], ["架空A", 60], ["架空B", 70])]), auto=True)
        self.assertEqual(p.decision_places, ())


class QuestionTests(unittest.TestCase):
    def test_no_question_for_an_obvious_table(self):
        p = project(["会員番号", "氏名", "電話番号"], *([f"ZZ-{i:04d}", f"架名{i}", f"000-0000-{i:04d}"] for i in range(6)))
        self.assertEqual([], questions(p))

    def test_amounts_are_not_mistaken_for_identifiers(self):
        p = project(["数量", "金額"], *([i, paste.Cell(7_000_000 + i, "#,##0")] for i in range(1, 9)))
        self.assertEqual(["number", "number"], [f.kind for f in p.regions[0].fields])
        self.assertEqual([], questions(p))

    def test_formula_over_a_running_number(self):
        p = project(["回", "倍"], *([i, paste.Cell(f"=A{i + 1}*2", formula=True)] for i in range(1, 6)))
        self.assertEqual("serial", p.regions[0].fields[0].kind)
        q = next(q for q in questions(p) if q.key == ("formula",))
        kept = finish(p, 5, answer(p, default_rules(p), q, True))[0]
        self.assertEqual("=A3*2", load_workbook(io.BytesIO(kept)).active["B3"].value)

    def test_formula_question_shows_the_formula_and_keeps_it_only_on_request(self):
        p = project(["数量", "単価", "計"], *([i, i * 10, paste.Cell(f"=A{i + 1}*B{i + 1}", formula=True)] for i in range(1, 6)))
        q = next(q for q in questions(p) if q.key == ("formula",))
        self.assertIn("A2*B2", q.detail)
        plain = finish(p, 5, default_rules(p))[0]
        kept = finish(p, 5, answer(p, default_rules(p), q, True))[0]
        self.assertNotIsInstance(load_workbook(io.BytesIO(plain)).active["C2"].value, str)
        self.assertEqual("=A2*B2", load_workbook(io.BytesIO(kept)).active["C2"].value)


if __name__ == "__main__":
    unittest.main()
