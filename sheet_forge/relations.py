"""Which number columns follow from others: totals, averages, quantity times price, differences.

Local only. A relation needs a heading that says so and has to hold in every source row. What leaves
this module is the operation and the columns, never a value; the result is computed from invented numbers.
"""
from __future__ import annotations
import re
import unicodedata
from openpyxl.utils import get_column_letter
from .inference import UNIT, bare, displayed

LIMIT = 40  # number columns considered in one table
HEADINGS = (
    ("average", re.compile(r"平均|(?<![a-z])(?:average|mean|avg)(?![a-z])")),
    ("sum", re.compile(r"(?<!累)計\Z|合計|総[額数点]|(?<![a-z])(?:total|sum)(?![a-z])")),
    ("product", re.compile(r"金額|小計|合計|代金|売上|料金|費\Z|額\Z|(?<!累)計\Z|(?<![a-z])(?:total|amount|price|sales)(?![a-z])")),
    ("difference", re.compile(r"差|残|利益|粗利|過不足|増減|収支|(?<![a-z])(?:balance|profit|difference)(?![a-z])")),
)


def compute(operation, values, places=None):
    """One cell from invented operands. None where an operand is missing and the result would mean nothing."""
    found = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if operation in ("product", "difference") and len(found) != 2 or not found:
        return None
    result = {"sum": lambda: sum(found), "average": lambda: sum(found) / len(found), "product": lambda: found[0] * found[1],
              "difference": lambda: found[0] - found[1]}[operation]()
    result = round(result, places if places is not None else 2 if operation == "average" else 6)
    return int(result) if float(result).is_integer() else result


def _number(value):
    if isinstance(value, str):  # An amount typed as text, with or without a unit.
        text = unicodedata.normalize("NFKC", value).strip()
        unit = UNIT.match(text)
        read = displayed(text) or (displayed(unit[1]) if unit else None)
        value = read[0] if read else None
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _places(values):
    return max((len(repr(round(v, 6)).split(".")[1].rstrip("0")) for v in values if isinstance(v, float) and "e" not in repr(round(v, 6))), default=0)


def relations(columns):
    """{column: "sum,B,C"} for ``columns`` of (column, heading, values by row), number columns only."""
    columns = [(c, label, [_number(v) for v in values]) for c, label, values in columns][:LIMIT]
    found, uses = {}, {}

    def reaches(start, goal):
        seen, left = set(), [start]
        while left:
            x = left.pop()
            if x == goal:
                return True
            if x not in seen:
                seen.add(x)
                left.extend(uses.get(x, ()))
        return False

    for column, label, target in columns:
        text = bare(label)
        rows = [i for i, v in enumerate(target) if v is not None]
        if len(rows) < 3 or len({target[i] for i in rows}) < 2:
            continue
        others = [x for x in columns if x[0] != column and not reaches(x[0], column)]
        places = _places([target[i] for i in rows])
        for operation, pattern in HEADINGS:
            if not pattern.search(text):
                continue
            group = next((g for g in _groups(operation, others) if _holds(operation, [x[2] for x in g], target, rows, places)), None)
            if group:
                uses[column] = tuple(x[0] for x in group)
                found[column] = ",".join((operation, *(get_column_letter(c) for c in uses[column])))
                break
    return found


def _groups(operation, others):
    n = len(others)
    if operation in ("sum", "average"):  # Neighbouring columns, the longest run first.
        for size in range(min(n, 24), 1, -1):
            for i in range(n - size + 1):
                yield others[i:i + size]
    else:
        for i in range(n):
            for j in range(n):
                if i < j or (operation == "difference" and i != j):
                    yield [others[i], others[j]]


def _holds(operation, operands, target, rows, places):
    whole = operation != "average" and all(isinstance(v, int) or v is None for column in operands for v in column)
    slack = 1e-6 if whole or operation in ("sum", "difference") else 10 ** -places - 1e-9
    for i in rows:
        value = compute(operation, [column[i] for column in operands], 9)
        if value is None or abs(value - target[i]) > slack:
            return False
    # A column of zeros or ones would make any column a "total" of its neighbour.
    return all(any(column[i] != target[i] for i in rows) for column in operands)
