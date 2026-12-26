"""What ordinary columns turn into. Every heading and value here is invented."""
import io
import unittest
from openpyxl import load_workbook
from sheet_forge import paste
from sheet_forge.inference import heading_range, hint
from sheet_forge.plan import default_rules, finish, questions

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
                                ("社会", "0,100,0"), ("社会保険料", "1000,98000,0"), ("平均点", "0,100,0"), ("年", "2015,2025,0"), ("前年", ""), ("売上比率", ""), ("消費", ""), ("資料", ""), ("係数", "")):
            with self.subTest(label=label):
                self.assertEqual(expected, heading_range(label))

    def test_decimals_keep_their_places(self):
        values = [c.value for c in made("身長", [f"{150 + i}.5" for i in N], True, 6)]
        self.assertTrue(all(145 <= v <= 190 for v in values))
        self.assertTrue(any(v != int(v) for v in values))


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
