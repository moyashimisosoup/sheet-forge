"""Columns that follow from other columns, and addresses split over several columns. Invented data only."""
import io, json, time, unittest
from dataclasses import replace
from datetime import datetime
from openpyxl import Workbook, load_workbook
from sheet_forge import paste
from sheet_forge.plan import default_rules, finish, kind_name, rule_for
from sheet_forge.relations import relations
from sheet_forge.schema_import import decode
from sheet_forge.studio import analyze

R = range(8)
FIRST, SECOND = [3 + i for i in R], [10 + i * 2 for i in R]
NAMES = [f"試{i}野 作{i}" for i in R]
GRADES = {"氏名": NAMES, "国語": FIRST, "数学": SECOND, "合計": [a + b for a, b in zip(FIRST, SECOND)], "平均": [(a + b) / 2 for a, b in zip(FIRST, SECOND)]}


def project(columns):
    rows = [list(columns)] + [[str(x) for x in row] for row in zip(*columns.values())]
    return paste.project_from_grid(*paste.grid_from_text("\r\n".join("\t".join(r) for r in rows)))


def values(raw):
    return [[c.value for c in row] for row in load_workbook(io.BytesIO(raw)).active.iter_rows(min_row=2)]


def make(columns, change=None, rows=30):
    p = project(columns)
    rules = default_rules(p)
    if change:
        change(p, rules)
    raw, report, used, _ = finish(p, rows, rules)
    return p, report, used, values(raw)


class Relations(unittest.TestCase):
    def test_totals_and_averages_follow_the_invented_numbers(self):
        _, report, used, rows = make(GRADES)
        self.assertEqual((used[(1, 4)].parameters, used[(1, 5)].parameters), ("sum,B,C", "average,B,C"))
        for row in rows:
            self.assertEqual(row[3], row[1] + row[2])
            self.assertAlmostEqual(row[4], (row[1] + row[2]) / 2, places=1)
        self.assertEqual([kind_name(f["kind"], f["generator_parameters"]) for f in report["output_schema"]["sheets"][0]["fields"]][3:], ["ほかの列の合計", "ほかの列の平均"])

    def test_amount_and_balance(self):
        q, u = [2 + i % 3 for i in R], [110 + 7 * i for i in R]
        _, _, used, rows = make({"数量": q, "単価": u, "金額": [a * b for a, b in zip(q, u)]})
        self.assertEqual(used[(1, 3)].parameters, "product,A,B")
        self.assertTrue(all(r[0] * r[1] == r[2] for r in rows))
        a, b = [900 + 31 * i for i in R], [200 + 7 * i for i in R]
        _, _, used, rows = make({"収入": a, "支出": b, "差引": [x - y for x, y in zip(a, b)]})
        self.assertEqual(used[(1, 3)].parameters, "difference,A,B")
        self.assertTrue(all(r[0] - r[1] == r[2] for r in rows))

    def test_amounts_stored_as_text(self):
        q, u = [2 + i % 3 for i in R], [1100 + 70 * i for i in R]
        book = Workbook()
        for row in [("数量", "単価", "金額"), *((f"{a}個", f"{b:,}円", f"{a * b:,}円") for a, b in zip(q, u))]:
            book.active.append(row)
        found = analyze(book, auto=True).regions[0].fields
        self.assertEqual([f.kind for f in found], ["number"] * 3)
        self.assertEqual(found[2].derived, "product,A,B")

    def test_one_row_that_disagrees_is_not_a_relation(self):
        broken = dict(GRADES, 合計=[*GRADES["合計"][:-1], 999])
        self.assertEqual(make(broken)[2][(1, 4)].kind, "number")
        self.assertEqual(relations([(1, "国語", [1, 2, 3, 4]), (2, "数学", [0] * 4), (3, "合計", [1, 2, 3, 4])]), {})
        self.assertEqual(relations([(1, "国語", [1, 2, 3]), (2, "数学", [4, 6, 5]), (3, "番号", [5, 8, 8])]), {})

    def test_no_cycles_and_no_slow_search(self):
        found = relations([(1, "残高", [7, 5, 3, 9]), (2, "合計", [9, 8, 5, 12]), (3, "差額", [2, 3, 2, 3])])
        self.assertEqual(found, {1: "difference,B,C"})
        columns, seed = [], [[1, 2, 3, 5], [2, 7, 1, 8]]
        for i in range(40):
            columns.append((i + 1, "計", seed[i] if i < 2 else [sum(c[2][k] for c in columns) for k in range(4)]))
        started = time.perf_counter()
        relations(columns)
        self.assertLess(time.perf_counter() - started, 5)

    def test_total_becomes_a_number_when_an_operand_is_no_number(self):
        def words(p, rules):
            rules[(1, 2)] = rule_for(p.regions[0].fields[1], "text", True)

        def removed(p, rules):
            rules[(1, 2)] = replace(rules[(1, 2)], kind="remove", parameters="")
        for change in (words, removed):
            self.assertEqual(make(GRADES, change)[2][(1, 4)].kind, "number")

    def test_blank_operands(self):
        rows = make(GRADES, lambda p, rules: rules.update({(1, 2): replace(rules[(1, 2)], blank_every=2)}))[3]
        self.assertEqual((rows[1][1], rows[1][3]), (None, rows[1][2]))

    def test_hidden_headings_hide_the_relation(self):
        p = project(GRADES)
        rules = {k: replace(rule_for(f, f.kind, False)) for r in p.regions for f in r.fields for k in [(r.key, f.column)]}
        report = finish(p, 5, rules)[1]
        self.assertNotIn("derived", json.dumps(report["output_schema"]))

    def test_heading_hidden_afterwards_hides_the_relation(self):
        _, report, used, _ = make(GRADES, lambda p, rules: rules.update({(1, 4): replace(rules[(1, 4)], approved_label=False)}))
        self.assertEqual((used[(1, 4)].kind, used[(1, 4)].parameters, used[(1, 5)].kind), ("number", "", "derived"))
        self.assertNotIn("合計", json.dumps(report["output_schema"], ensure_ascii=False))

    def test_structure_json_makes_the_same_workbook(self):
        day = [f"2025/6/{i + 1} " for i in R]
        table = dict(GRADES, 入室=[d + "9:00" for d in day], 退室=[d + "12:30" for d in day], 都道府県=[f"仮{i}県" for i in R], 市区町村=[f"仮{i}市" for i in R])
        p = project(table)
        raw, report, _, _ = finish(p, 12, default_rules(p))
        again = decode(json.loads(json.dumps(report["output_schema"])))
        second, report2, _, _ = finish(again.project, 12, again.rules)
        self.assertEqual(values(raw), values(second))
        self.assertEqual(report["output_schema"], report2["output_schema"])

    def test_in_and_out_on_the_same_day(self):
        day = [f"2025/6/{i + 1} " for i in R]
        rows = make({"氏名": NAMES, "入室": [d + "9:00" for d in day], "退室": [d + "12:30" for d in day]})[3]
        for _, start, end in rows:
            self.assertIsInstance(start, datetime)
            self.assertTrue(start.date() == end.date() and start < end)

    def test_address_split_over_columns(self):
        table = {"氏名": NAMES, "都道府県": ["甲県", "乙県"] * 4, "市区町村": [f"仮{i}市" for i in R], "番地": [f"{i + 1}-2-3" for i in R], "建物名": [f"仮{i}荘" for i in R]}
        row = make(table)[3][0]
        self.assertEqual(row[1:], ["架空県", "見本市", "サンプル町1丁目1番", "サンプルビル101号"])
        two = make({"会社": [f"仮{i}社" for i in R], "住所1": [f"乙県仮市甲町{i + 1}" for i in R], "住所2": [f"仮{i}荘" for i in R]})[3][0]
        self.assertNotEqual(two[1], two[2])


if __name__ == "__main__":
    unittest.main()
