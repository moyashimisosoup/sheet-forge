"""Many invented tables, each value carrying its own marker: nothing may survive, and nothing may stop."""
import io
import json
import os
import random
import tempfile
import unittest
import zipfile
from datetime import date, time
from pathlib import Path
from unittest.mock import patch
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.workbook.defined_name import DefinedName
from sheet_forge import core, paste
from sheet_forge.gui import read_previews
from sheet_forge.plan import answer, default_rules, finish, questions
from sheet_forge.studio import load_project

HEADINGS = ("氏名", "フリガナ", "メール", "電話番号", "郵便番号", "住所", "会員番号", "クラス", "備考", "満足度", "参加日", "金額", "担当", "連絡先", "数量", "Q1. ご意見\n（任意）", "内線", "開始時刻")


def value(r, mark):
    """(cell value, True if it carries the marker)"""
    pick = r.randrange(9)
    if pick < 3:
        return f"値{mark}"
    if pick == 3:
        return f"{mark}@example.invalid"
    if pick == 4:
        return f"=1+{r.randrange(9)}"
    return (r.randrange(1, 10 ** r.randrange(1, 9)), date(2025, 1, r.randrange(1, 28)), time(r.randrange(24), 5), r.random() * 100)[pick - 5]


def random_book(seed, path):
    r = random.Random(seed)
    marks, w = [], Workbook()

    def mark():
        marks.append("zq" + "".join(r.choice("bcdfghjkmp") for _ in range(9)))
        return marks[-1]
    for n in range(r.randrange(1, 4)):
        s = w.active if n == 0 else w.create_sheet(f"Sheet{mark()}")
        row = r.randrange(1, 4)
        for _ in range(r.randrange(1, 3)):
            left, columns = r.randrange(1, 4), r.sample(HEADINGS, r.randrange(2, 7))
            for c, heading in enumerate(columns):
                s.cell(row, left + c, heading)
                same = r.random() < .5
                kind = r.randrange(1 << 30)
                for i in range(1, r.randrange(2, 14)):
                    if r.random() < .9:
                        s.cell(row + i, left + c, value(random.Random(kind) if same else r, mark()))
            row += 16
        s.cell(row, 1).comment = Comment(mark(), mark())
        s.oddHeader.center.text = mark()
        if n and r.random() < .3:
            s.sheet_state = "hidden"
    w.properties.creator = mark()
    name = mark()
    w.defined_names[name] = DefinedName(name, attr_text="Sheet!$A$1")
    w.save(path)
    w.close()
    return marks


class Sweep(unittest.TestCase):
    def leaks(self, raw, report, marks):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            parts = "".join(n + z.read(n).decode("utf-8", "replace") for n in z.namelist())
        everything = (parts + json.dumps(report, ensure_ascii=False)).casefold()
        return [m for m in marks if m in everything]

    def test_random_books(self):
        with tempfile.TemporaryDirectory() as folder:
            for seed in range(int(os.environ.get("SHEET_FORGE_SWEEP", "60"))):
                with self.subTest(seed=seed):
                    path = Path(folder) / f"{seed}.xlsx"
                    marks = random_book(seed, path)
                    before = path.read_bytes()
                    project = load_project(path, auto=True)
                    rules = default_rules(project)
                    raw, report, used, _ = finish(project, 10, rules)
                    self.assertEqual([], self.leaks(raw, report, marks))
                    self.assertEqual(len(project.regions), len(read_previews(raw, report)))
                    # Any sequence of answers, then the protected mode.
                    answered = set()
                    while left := questions(project, answered):
                        q = left[0]
                        # Confirming a first row as headings is an approval to show it; everything else must stay safe.
                        choice = q.choices[0] if q.key[0] == "header" else q.choices[seed % len(q.choices)]
                        rules = answer(project, rules, q, choice[1])
                        answered.add(q.key)
                    raw, report, *_ = finish(project, None, rules)
                    self.assertEqual([], self.leaks(raw, report, marks))
                    raw, report, *_ = finish(project, 10, rules, mode="機密構造保護")
                    self.assertEqual([], self.leaks(raw, report, marks))
                    self.assertFalse(any(h in json.dumps(report, ensure_ascii=False) for h in ("氏名", "会員番号")))
                    self.assertEqual(before, path.read_bytes())

    def test_random_clips(self):
        for seed in range(40):
            with self.subTest(seed=seed):
                r, marks = random.Random(seed), []
                columns = r.sample([h for h in HEADINGS if "\n" not in h], 4)
                lines = ["\t".join(columns)]
                for _ in range(r.randrange(3, 20)):
                    marks += ["zq" + "".join(r.choice("bcdfghjkmp") for _ in range(9)) for _ in range(4)]
                    lines.append("\t".join(m if r.random() < .6 else str(r.randrange(10 ** 6)) for m in marks[-4:]))
                for headings in (True, False):
                    project = paste.project_from_grid(*paste.grid_from_text("\r\n".join(lines[0 if headings else 1:])), headings=headings)
                    raw, report, *_ = finish(project, 10, default_rules(project))
                    self.assertEqual([], self.leaks(raw, report, marks))
                    book = load_workbook(io.BytesIO(raw))
                    text, fragment = paste.for_clipboard(list(book.active.iter_rows()))
                    self.assertFalse(any(m in text + fragment for m in marks))


    def finished(self, *lines, rows=10):
        """Both modes must produce a result that holds none of the body cells."""
        project = paste.project_from_grid(*paste.grid_from_text("\r\n".join("\t".join(x) for x in lines)))
        cells = {x for line in lines[1:] for x in line}
        for mode in ("標準", "機密構造保護"):
            raw, *_ = finish(project, rows, default_rules(project), mode=mode)
            body = [str(c.value) for row in load_workbook(io.BytesIO(raw)).active.iter_rows(min_row=2) for c in row]
            self.assertTrue(body)
            self.assertEqual([], [(b, c) for b in body for c in cells if len(c) > 5 and c in b])
        return body

    def test_source_that_looks_like_dummy_data(self):
        """Tables often hold sample entries. The fixed parts of generated values must not stop the output."""
        for word in ("Sample", "Sample-0001", "example.com", "user0001@example.com", "000-0000", "000-0000-0001", "カクウ タロウ", "カクウ ハナコ0002",
                     "架空 太郎0001", "架空県見本市サンプル町", "架空県見本市サンプル町1丁目1番"):
            with self.subTest(word=word):
                self.finished(["番号", "氏名", "フリガナ", "メール", "電話番号", "住所", "郵便番号", "備考"],
                              *([str(i), f"架{i}", f"カ{i}", f"a{i}@b.invalid", f"000-111-{i:04d}", f"架市{i}", f"999-{i:04d}", word if i == 2 else f"メモ{i}"] for i in range(1, 9)))

    def test_ids_that_contain_each_other(self):
        for first, second in (("{:06d}", "AB-{:06d}"), ("{:06d}", "AB{:06d}"), ("S{:05d}", "S{:05d}@x"), ("AB-{:04d}", "X-AB-{:04d}")):
            with self.subTest(second=second):
                self.finished(["会員番号", "ログインID", "備考"], *([first.format(i), second.format(i), f"メモ{i}"] for i in range(1, 60)), rows=60)


class Saving(unittest.TestCase):
    def test_failed_write_leaves_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "new.json"
            opened = Path.open

            def broken(self, *a, **k):
                f = opened(self, *a, **k)
                return Failing(f)
            with patch.object(Path, "open", broken), self.assertRaises(OSError):
                core.write_new(path, b"x" * 100)
            self.assertEqual([], os.listdir(folder))
            core.write_new(path, b"first")
            with self.assertRaises(FileExistsError):
                core.write_new(path, b"second")
            self.assertEqual(b"first", path.read_bytes())


class Failing:
    def __init__(self, f):
        self.f = f

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.f.close()

    def write(self, raw):
        self.f.write(raw[:10])
        raise OSError("disk full")

    def flush(self):
        self.f.flush()

    def close(self):
        self.f.close()


if __name__ == "__main__":
    unittest.main()
