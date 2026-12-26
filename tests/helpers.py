"""Independently invented workbooks. Never derived from a real file."""
from datetime import date, datetime
import tempfile
from pathlib import Path
from openpyxl import Workbook


def book(testcase, fill):
    folder = tempfile.TemporaryDirectory()
    testcase.addCleanup(folder.cleanup)
    path = Path(folder.name) / "synthetic.xlsx"
    w = Workbook()
    fill(w)
    w.save(path)
    w.close()
    return path


def roster(w):
    s = w.active
    s.append(["出席番号", "氏名", "国語", "数学"])
    for i in range(1, 41):
        s.append([i, f"架名{i:02d}氏", 40 + (i * 7) % 61, 35 + (i * 11) % 66])


def two_classes(w):
    s = w.active
    s.append(["番号", "氏名", "得点"])
    for group in range(2):
        for i in range(1, 41):
            s.append([i, f"架名{group}{i:02d}", (i * 7 + group) % 101])


def survey(w):
    s = w.active
    s.append(["タイムスタンプ", "性別", "満足度"])
    for i in range(12):
        s.append([datetime(2025, 5, 1, 9, i), "男性" if i % 2 else "女性", i % 5 + 1])
    t = w.create_sheet("集計")
    for row in (["項目", "件数"], ["性別", 12], ["満足度", 12]):
        t.append(row)


def captioned(w):
    s = w.active
    s["A1"] = "架空イベント参加者一覧"
    s["A3"], s["B3"], s["C3"] = "氏名", "メール", "参加日"
    for i in range(5):
        s.append([f"架名{i}", f"q{i}@example.invalid", date(2025, 1, i + 1)])


def invoice(w):
    s = w.active
    s.append(["品名", "数量", "単価", "金額"])
    for i in range(2, 7):
        s.append([f"架品{i}", i, i * 10, f"=B{i}*C{i}"])
    s.append(["合計", None, None, "=SUM(D2:D6)"])


def stacked(w):
    for row in (["氏名", "点数"], ["架名", 11], ["架名2", 12], [], ["部門", "人数"], ["架部", 13]):
        w.active.append(row)
