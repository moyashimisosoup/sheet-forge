"""What ordinary columns turn into. Every heading and value here is invented."""
import io
import json
import unittest
from openpyxl import load_workbook
from sheet_forge import paste
from sheet_forge.inference import heading_period, heading_range, hint, name_part
from sheet_forge.plan import answer, default_rules, finish, kind_name, questions, rule_for
from sheet_forge.schema_import import decode

from sheet_forge.core import ForgeError

NAMES = [f"架野{x}" for x in ("そら", "うみ", "りく", "はる", "なぎ", "いと", "れお", "ふみ", "あお", "ゆめ", "こと", "しお")]
N = range(12)


def table(label, values, as_text):
    """The column between two others, as cells or as the plain text of a selection."""
    rows = [["番号", label, "自由"]] + [[f"k{i}x", v, f"z{i}"] for i, v in enumerate(values)]
    if as_text:
        return paste.project_from_grid(*paste.grid_from_text("\r\n".join("\t".join(map(str, r)) for r in rows)))
    return paste.project_from_grid([[paste.Cell(v) for v in r] for r in rows])


def kind(label, values, as_text=False):
    return table(label, values, as_text).regions[0].fields[1].kind


def made(label, values, as_text=False, rows=4):
    p = table(label, values, as_text)
    raw, *_ = finish(p, rows, default_rules(p))
    sheet = load_workbook(io.BytesIO(raw)).active
    return [sheet.cell(r, 2) for r in range(2, rows + 2)]


def finish_(project, rows):
    rules = default_rules(project)
    raw, report, rules, _ = finish(project, rows, rules)
    return project, rules, raw, report


class WrittenValueTests(unittest.TestCase):
    CASES = (
        ("生年月日", "date", [f"2005/{i + 1}/{i + 3}" for i in N]), ("入会日", "date", [f"2025年4月{i + 1}日" for i in N]),
        ("申込日", "date", [f"2025-04-{i + 1:02d}" for i in N]), ("実施日", "date", [f"6月{i + 1}日(月)" for i in N]),
        ("記入日", "date", [f"4/{i + 1}" for i in N]), ("生年月日", "date", [f"平成元年{i + 1}月3日" for i in N]),
        ("提出期限", "date", [f"R7.6.{i + 1}" for i in N]), ("対象年月", "date", [f"2025/{i + 1:02d}" for i in N]),
        ("更新日時", "datetime", [f"2025/04/{i + 1:02d} 13:{i + 10}" for i in N]), ("開始時刻", "time", [f"{i + 8}:30" for i in N]),
        ("金額", "number", [f"{i * 1300 + 500:,}" for i in N]), ("費用", "number", [f"￥{i * 1300 + 500:,}" for i in N]),
        ("支払額", "number", [f"{i * 1200 + 800}円" for i in N]), ("得点", "number", [f"{60 + i}点" for i in N]),
        ("出席率", "number", [f"{80 + i}%" for i in N]), ("人数", "number", [str(i * 3 + 2) for i in N]),
    )

    def test_dates_and_amounts_typed_as_text(self):
        for label, expected, values in self.CASES:
            with self.subTest(label=label, first=values[0]):
                self.assertEqual(expected, kind(label, values))
                cells = made(label, values)
                self.assertNotIn(cells[0].data_type, "s")
                self.assertFalse({str(c.value) for c in cells} & {v for v in values if not v.isdigit()})  # Small counts may coincide.

    def test_formats_follow_what_was_shown(self):
        self.assertEqual("#,##0", made("金額", [f"{i * 1300 + 500:,}" for i in N])[0].number_format)
        self.assertEqual("0%", made("出席率", [f"{80 + i}%" for i in N])[0].number_format)
        self.assertEqual("yyyy/mm/dd", made("申込日", [f"2025-04-{i + 1:02d}" for i in N])[0].number_format)

    def test_text_that_only_resembles_a_number_or_date_stays_text(self):
        for label, values in (("バージョン", [f"1.{i}.0" for i in N]), ("期間", [f"2025/4/{i + 1}～2025/5/{i + 1}" for i in N]), ("授業回", [f"第{i + 1}回" for i in N]),
                              ("候補日", [f"4/{i + 1}, 4/{i + 2}" for i in N]), ("暗号", ["2025/13/40"] * 5 + [f"x{i}" for i in N])):
            with self.subTest(label=label):
                self.assertIn(kind(label, values), ("text", "id"))
        # Digits without a word for a quantity may be a code: leave them alone.
        self.assertEqual("id", kind("部屋番号", [str(101 + i) for i in N]))
        self.assertEqual("phone", kind("携帯番号", [f"0000000{1000 + i}" for i in N]))

    def test_pasted_text_reads_the_same_displays(self):
        for text, expected in (("平成17年4月3日", (2005, 4, 3)), ("令和元年5月1日", (2019, 5, 1)), ("S50.4.3", (1975, 4, 3)), ("2025/4/1(火)", (2025, 4, 1))):
            value = paste.read_value(text).value
            self.assertEqual(expected, (value.year, value.month, value.day))
        for text in ("平成17年13月3日", "R7.2.30", "0012", "1-2", "3年2組"):
            self.assertEqual(text, paste.read_value(text).value)


class HeadingTests(unittest.TestCase):
    def test_people(self):
        for label in ("生徒名", "児童", "職員名", "社員の名", "姓", "名", "担任", "参加者2", "保護者（父）", "Full Name", "name"):
            with self.subTest(label=label):
                self.assertEqual("name", kind(label, NAMES))
        self.assertEqual("kana", kind("セイ", ["カノ", "ヤマ", "カワ", "シマ", "ハラ", "タノ", "サワ", "モト", "キノ", "ムラ", "イノ", "ウエ"]))

    def test_words_about_people_are_not_people(self):
        for label in ("参加者の声", "生徒会", "Product name", "学校名", "勤務先"):
            with self.subTest(label=label):
                self.assertEqual("text", kind(label, NAMES))
        self.assertEqual("category", kind("保護者との関係", ["父", "母", "祖母"] * 4))
        self.assertEqual("", hint("Company Name"))
        self.assertEqual("", hint("IP address"))

    def test_other_people_are_asked_about(self):
        for label in ("予約者", "受取人"):
            p = table(label, NAMES, False)
            self.assertEqual(["name", "text"], [v for _, v in questions(p, {("header", p.regions[0].key)})[0].choices])

    def test_ranges(self):
        for label, expected in (("拠点数", "1,60,0"), ("点検数", "1,60,0"), ("評価額", "1000,98000,0"), ("評価", "1,5,0"), ("学年", "1,6,0"), ("食費（月）", "1000,98000,0"),
                                ("社会", "0,100,0"), ("社会保険料", "1000,98000,0"), ("平均点", "0,100,0"), ("年", "2015,2025,0"), ("前年", ""), ("出版年", "2015,2025,0"), ("世帯数", "100,50000,0"), ("Test score", "0,100,0"), ("Page", ""), ("Age", "18,79,0"), ("Account", ""), ("売上比率", ""), ("消費", ""), ("資料", ""), ("係数", "")):
            with self.subTest(label=label):
                self.assertEqual(expected, heading_range(label))

    def test_decimals_keep_their_places(self):
        values = [c.value for c in made("身長", [f"{150 + i}.5" for i in N], True, 6)]
        self.assertTrue(all(145 <= v <= 190 for v in values))
        self.assertTrue(any(v != int(v) for v in values))


class NamePartTests(unittest.TestCase):
    """A name split over two columns becomes one invented name split the same way."""
    PARTS = (("姓", "family"), ("苗字", "family"), ("生徒姓", "family"), ("保護者の姓", "family"), ("氏名（姓）", "family"), ("姓（カナ）", "family"), ("姓カナ", "family"), ("セイ", "family"),
             ("Last Name", "family"), ("Surname", "family"), ("student_last_name", "family"), ("姓2", "family"), ("旧姓", "family"),
             ("名", "given"), ("氏名（名）", "given"), ("名（カナ）", "given"), ("メイ", "given"), ("下の名前", "given"), ("First Name", "given"), ("given_name", "given"),
             ("氏名", ""), ("姓名", ""), ("生徒名", ""), ("社員の名", ""), ("名前", ""), ("フリガナ", ""), ("Full Name", ""), ("name", ""), ("氏名（姓・名）", ""), ("担当", ""))

    def test_headings(self):
        for label, part in self.PARTS:
            with self.subTest(label=label):
                self.assertEqual(part, name_part(label))
                if part:
                    self.assertIn(kind(label, NAMES), ("name", "kana"))

    def split(self, labels, rows=4):
        source = [paste.Cell(x) for x in labels]
        body = [[paste.Cell(f"架{'野山川原'[i % 4]}"), paste.Cell(f"そ{'らうみく'[i % 4]}{'あいう'[i % 3]}"), paste.Cell("カノ"), paste.Cell(f"ソ{'ラウミク'[i % 4]}")] for i in N]
        return finish_(paste.project_from_grid([source] + body), rows)

    def test_both_columns_make_one_name(self):
        project, rules, raw, report = self.split(("姓", "名", "セイ", "メイ"))
        sheet = load_workbook(io.BytesIO(raw)).active
        self.assertEqual(["姓", "名", "セイ", "メイ"], [c.value for c in sheet[1]])
        self.assertEqual(["架空0001", "太郎0001", "カクウ0001", "タロウ0001"], [c.value for c in sheet[2]])
        self.assertEqual(["架空0002", "花子0002", "カクウ0002", "ハナコ0002"], [c.value for c in sheet[3]])
        self.assertFalse([q for q in questions(project)])

    def test_repeated_family_names_are_still_names(self):
        self.assertEqual("name", kind("姓", ["架野", "架山", "架川"] * 4))
        self.assertEqual("name", kind("Last Name", ["架野", "架山"] * 6))

    def test_structure_json_keeps_the_part(self):
        _, _, _, report = self.split(("姓", "名", "セイ", "メイ"))
        bad = json.loads(json.dumps(report["output_schema"]))
        again = decode(bad)
        self.assertEqual(["family", "given", "family", "given"], [again.rules[k].parameters for k in sorted(again.rules)])
        for field in (bad["sheets"][0]["fields"][0], bad["sheets"][0]["regions"][0]["fields"][0]):
            field["generator_parameters"] = ["秘密"]
        with self.assertRaises(ForgeError):
            decode(bad)

    def test_a_hidden_heading_hides_the_part(self):
        p = table("姓", NAMES, False)
        self.assertEqual("", default_rules(p, keep=False)[(p.regions[0].key, 2)].parameters)

    def test_invented_parts_avoid_the_source(self):
        for label, source, expected in (("姓", "架空0001", "見本1001"), ("名", "太郎0001", "太郎1001")):
            p = table(label, [source] + NAMES[1:], False)
            rules = default_rules(p)
            rules[(p.regions[0].key, 2)] = rule_for(p.regions[0].fields[1], "name", True)
            raw, *_ = finish(p, 12, rules)
            self.assertEqual(expected, load_workbook(io.BytesIO(raw)).active["B2"].value)

    def test_screen_name(self):
        self.assertEqual(["氏名（姓）", "フリガナ（名）", "氏名", "数値"], [kind_name("name", ("family",)), kind_name("kana", ["given"]), kind_name("name"), kind_name("number", (1, 5, 0))])


class WholeTableTests(unittest.TestCase):
    """Columns of one table have to make sense next to each other."""
    def build(self, columns, rows=30):
        body = [[str(columns[k][i % len(columns[k])]) for k in columns] for i in N]
        p, rules, raw, report = finish_(paste.project_from_grid(*paste.grid_from_text("\r\n".join("\t".join(r) for r in [list(columns)] + body))), rows)
        sheet = load_workbook(io.BytesIO(raw)).active
        self.assertEqual(list(columns), [c.value for c in sheet[1]])
        return p, [[sheet.cell(r, c).value for r in range(2, rows + 2)] for c in range(1, len(columns) + 1)], report

    def test_start_comes_before_end(self):
        _, (shift_in, shift_out, start, due, born, joined), report = self.build({
            "出勤": ["9:00", "13:00"], "退勤": ["17:00", "21:00"], "開始日": [f"2025/4/{i + 1}" for i in N], "期限": [f"2025/5/{i + 1}" for i in N],
            "生年月日": [f"1990/3/{i + 1}" for i in N], "入会日": [f"2020/3/{i + 1}" for i in N]})
        for low, high in ((shift_in, shift_out), (start, due), (born, joined), (joined, start)):
            self.assertTrue(all(a < b for a, b in zip(low, high)))
        self.assertTrue(all(v.year < 2015 for v in start + due + born + joined))  # Never mistaken for a current record.
        self.assertTrue(all(v.minute % 5 == 0 for v in shift_in + shift_out))
        again = decode(json.loads(json.dumps(report["output_schema"])))
        self.assertEqual("08:00,11:00", again.rules[min(again.rules)].parameters)

    def test_times_without_a_known_heading_are_in_the_daytime(self):
        self.assertTrue(all(8 <= c.value.hour < 20 for c in made("時刻", [f"{i + 8}:30" for i in N], rows=30)))

    def test_different_people_and_numbers(self):
        _, (name, kana, guardian, reading, tel, fax), _ = self.build({
            "氏名": NAMES, "フリガナ": [f"カノ {x}ラ" for x in "アイウエオカキクケコサシ"], "保護者名": NAMES[::-1], "保護者（カナ）": [f"カノ {x}ミ" for x in "アイウエオカキクケコサシ"],
            "電話": [f"000-0000-{1000 + i}" for i in N], "FAX": [f"000-0000-{2000 + i}" for i in N]})
        self.assertFalse(set(name) & set(guardian))
        self.assertFalse(set(tel) & set(fax))
        self.assertEqual(("架空 太郎0001", "カクウ タロウ0001", "架空 蓮0001", "カクウ レン0001"), (name[0], kana[0], guardian[0], reading[0]))

    def test_hidden_headings_give_the_same_table_from_the_structure(self):
        p = paste.project_from_grid([[paste.Cell(x) for x in ("氏名", "フリガナ", "保護者名")]] + [[paste.Cell(a), paste.Cell("カノ ソラ" + a[2:]), paste.Cell(b)] for a, b in zip(NAMES, NAMES[::-1])])
        raw, report, *_ = finish(p, 5, default_rules(p, keep=False))
        again = decode(json.loads(json.dumps(report["output_schema"])))
        second, *_ = finish(again.project, None, again.rules, again.sheets)
        first, second = ([[c.value for c in r] for r in load_workbook(io.BytesIO(x)).active] for x in (raw, second))
        self.assertEqual(first, second)
        self.assertNotEqual(first[1][0], first[1][2])

    def test_expense_list_has_an_evident_heading(self):
        p, _, _ = self.build({"日付": [f"4/{i + 1}" for i in N], "科目": ["交通費", "会議費", "消耗品費"], "摘要": [f"{x}へ移動" for x in NAMES], "支払先": [f"{x}商店" for x in NAMES], "精算済": ["済", "未"]})
        self.assertEqual([], questions(p))

    def test_marks_are_choices(self):
        self.assertEqual("category", kind("4/3", ["○"] * 12))
        self.assertEqual("category", kind("4/4", ["○", "×"] * 6))
        self.assertEqual("text", kind("略号", list("abcdefghijkl")))

    def test_periods_by_heading(self):
        for label, expected in (("生年月日", "1960-01-01,1989-12-31"), ("返却期限", "2010-01-01,2014-12-31"), ("締切日", "2010-01-01,2014-12-31"), ("申込日", ""), ("End date", "2010-01-01,2014-12-31"), ("Calendar", "")):
            with self.subTest(label=label):
                self.assertEqual(expected, heading_period(label, "date"))
        for label, expected in (("休憩", "00:15,02:00"), ("退勤時刻", "16:00,20:00"), ("開始", "08:00,11:00"), ("時刻", "")):
            with self.subTest(label=label):
                self.assertEqual(expected, heading_period(label, "time"))


class ApprovedHeadingTests(unittest.TestCase):
    def test_showing_a_heading_brings_its_range(self):
        p = table("社外秘の売上", [1000 + i for i in N], False)
        rules = default_rules(p)
        key = (p.regions[0].key, 2)
        self.assertEqual((False, ""), (rules[key].approved_label, rules[key].parameters))
        q = next(q for q in questions(p) if q.key == ("risky",))
        self.assertEqual((True, "1000,98000,0"), (lambda r: (r.approved_label, r.parameters))(answer(p, rules, q, True)[key]))


class CollisionTests(unittest.TestCase):
    def test_invented_postal_codes_spread_over_the_whole_range(self):
        source = [f"000-{n:04d}" for n in range(5, 10000, 830)]
        values = [c.value for c in made("郵便番号", source, rows=1000)]
        self.assertEqual(1000, len(set(values)))
        self.assertFalse(set(values) & set(source))


class NumericIdTests(unittest.TestCase):
    def test_numbers_have_as_many_digits_as_the_source(self):
        for label, first, size in (("学籍番号", 2500000, 7), ("JANコード", 4900000000000, 13), ("部屋番号", 201, 3)):
            with self.subTest(label=label):
                source = [first + i * 7 for i in N]
                ids = [c.value for c in made(label, source, rows=30)]
                self.assertEqual({size}, {len(str(v)) for v in ids})
                self.assertEqual(30, len(set(ids)))
                self.assertFalse(set(ids) & set(source))

    def test_source_that_already_uses_the_first_numbers(self):
        source = list(range(1000000, 1000012))
        ids = [c.value for c in made("学籍番号", source, rows=30)]
        self.assertFalse(set(ids) & set(source))
        self.assertEqual({7}, {len(str(v)) for v in ids})

    def test_leading_zeros_in_the_format_still_start_low(self):
        p = paste.project_from_grid([[paste.Cell("会員番号"), paste.Cell("氏名")]] + [[paste.Cell(500 + i, "00000"), paste.Cell(n)] for i, n in enumerate(NAMES)])
        raw, *_ = finish(p, 3, default_rules(p))
        cell = load_workbook(io.BytesIO(raw)).active["A2"]
        self.assertEqual((0, "00000"), (cell.value, cell.number_format))


if __name__ == "__main__":
    unittest.main()
