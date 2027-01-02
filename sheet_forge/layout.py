"""Find tables on a sheet and judge whether a first row really is a heading. Local only."""
from __future__ import annotations
import re
from datetime import date, datetime, time
from openpyxl.utils.cell import range_boundaries
from .core import ForgeError
from .inference import EMAIL, PHONE, POSTAL, HEADING_WORDS, digits, heading_like, normal

MAX_TABLES = 8
TOTAL = re.compile(r"(?:総?合計|総計|小計|計|平均(?:点|値)?|最高点?|最低点?|total|sum|average)\Z")
NOTE = re.compile(r"[※＊*]|注[:：)）]|[(（]注")
SUFFIX = tuple("名日点数額率計組班金")  # weak: people are called 春日 or 真名, too
QUESTION = re.compile(r".{8,}(?:か|ください|下さい)[。.?？]*\Z|.{4,}[?？]\Z", re.S)


def overlap(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def header_depth(ws, box):
    """Infer only a bounded leading merged header; manual selection can override."""
    l, t, r, b = box
    depth = 1
    for _ in range(5):
        previous = depth
        for m in ws.merged_cells.ranges:
            if m.min_col >= l and m.max_col <= r and t <= m.min_row <= t + depth - 1:
                depth = max(depth, m.max_row - t + 1 + (1 if m.max_col > m.min_col else 0))
        if depth == previous:
            break
    if not 1 <= depth <= 5 or t + depth - 1 > b:
        raise ForgeError("Select header depth and range")
    return depth


def header_text(cell):
    """Headings are often numbers or dates (question numbers, days). Formulas are never read as names."""
    value = cell.value
    if cell.data_type in ("f", "e") or value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str):
        return value.replace("\r\n", "\n").replace("\r", "\n")
    if isinstance(value, datetime):
        value = value.date() if value.time() == time() else value
    if isinstance(value, (date, time)):
        return value.isoformat() if not isinstance(value, datetime) else value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() and abs(value) < 10**15 else str(value)
    return ""


def _family(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, (date, datetime, time)):
        return "date"
    return "text"


def _names_a_column(text):
    """2 for a clear heading word or question, 1 for a mere suffix, 0 for neither."""
    plain = re.sub(r"[(（\[【].*?[)）\]】]", "", normal(text)).strip()
    if heading_like(text) or QUESTION.match(plain):
        return 2
    return 1 if plain.endswith(SUFFIX) else 0


def _named(texts):
    """Most of the row must read like headings; suffixes alone need several columns to count."""
    marks = [_names_a_column(t) for t in texts]
    return bool(marks) and sum(m > 0 for m in marks) * 2 > len(marks) and (2 in marks or len(marks) >= 3)


def header_doubt(heads, bodies, below=False):
    """True when the heading row could be an ordinary record, so names in it might be personal data.

    ``below``: the table sits under another one in the same columns, so it may be the rest of that table
    after a blank row.
    """
    pairs = [(h, b) for h, b in zip(heads, bodies) if h is not None]
    if not pairs:
        return False
    numbers = [h for h, _ in pairs if _family(h) == "number"]
    counted = len(numbers) >= 2 and all(b - a == 1 for a, b in zip(numbers, numbers[1:]))
    for head, body in pairs:
        kind = _family(head)
        same = [v for v in body if _family(v) == kind]
        if kind in ("number", "date", "bool"):
            if not counted and same and len(same) * 2 >= len(body):
                return True
            continue
        text = normal(head)
        if EMAIL.match(text) or POSTAL.match(text) or (PHONE.match(text) and 10 <= digits(text) <= 12):
            return True
        shape = re.sub(r"[0-9]", "0", text)
        if digits(text) >= 3 and any(re.sub(r"[0-9]", "0", normal(v)) == shape for v in same[:20]):
            return True
    texts = [(h, b) for h, b in pairs if isinstance(h, str)]
    if not texts:
        return not counted and not any(b for _, b in pairs)
    if _named([h for h, _ in texts]):
        return False
    # Words above a column of numbers or dates are a heading. Words above words prove nothing: ask.
    # So do one or two values, and anything that could continue the table above.
    return below or not any(len(b) >= 3 and sum(_family(v) != "text" for v in b) * 2 > len(b) for _, b in texts)


def _bounds(points):
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return min(xs), min(ys), max(xs), max(ys)


def _split(points, merges, leaves, limit):
    """Cut at the widest blank row or column band until every group is contiguous."""
    best = None
    for axis in (1, 0):
        used = sorted({p[axis] for p in points})
        for lo, hi in zip(used, used[1:]):
            if hi - lo > 1 and (best is None or hi - lo > best[0]):
                if not any(m[axis] <= lo and m[axis + 2] >= hi for m in merges):
                    best = (hi - lo, axis, lo)
    if best is None or len(leaves) >= limit:
        leaves.append(points)
        return
    _, axis, lo = best
    _split([p for p in points if p[axis] <= lo], merges, leaves, limit)
    _split([p for p in points if p[axis] > lo], merges, leaves, limit)


def _row(ws, box, row):
    return [ws.cell(row, c).value for c in range(box[0], box[2] + 1)]


def _continues(ws, above, below):
    """A blank row inside one list: the lower block has no heading of its own."""
    if below[0] < above[0] or below[2] > above[2] or not 0 < below[1] - above[3] <= 4 or above[3] <= above[1]:
        return False
    first = [(c, ws.cell(below[1], c).value) for c in range(below[0], below[2] + 1)]
    first = [(c, v) for c, v in first if v is not None]
    if not first or all(ws.cell(above[1], c).value == v for c, v in first):
        return False
    pairs = [(_family(ws.cell(above[3], c).value), _family(v)) for c, v in first]
    pairs = [(a, b) for a, b in pairs if a]
    if any(b != "text" for _, b in pairs):
        return bool(pairs) and all(a == b for a, b in pairs)
    if _named([v for _, v in first if isinstance(v, str)]):
        return False
    if below[3] > below[1] and any(_family(ws.cell(below[1] + 1, c).value) not in ("", "text") for c, _ in first):
        return False
    return bool(pairs) and all(a == b for a, b in pairs)


def _trim(ws, box, merges, remarks):
    l, t, r, b = box
    for _ in range(5):
        if b - t < 2:
            break
        top, following = [sum(v is not None for v in _row(ws, box, y)) for y in (t, t + 1)]
        bridged = any(m[1] <= t <= m[3] and overlap(m, (l, t, r, t)) for m in merges)
        if bridged or top > 2 or following < max(2, top + 1, 4 if top == 2 else 0):
            break
        t += 1
        remarks.append("caption")
    for _ in range(5):
        if b - t < 2:
            break
        values = [v for v in _row(ws, (l, t, r, b), b) if v is not None]
        texts = [re.sub(r"\s", "", normal(v)) for v in values if isinstance(v, str) and not v.startswith("=")]
        if texts and TOTAL.match(texts[0]) and len(values) > len(texts):
            remarks.append("total")
        elif len(values) == 1 and texts and r > l and NOTE.match(texts[0]):
            remarks.append("caption")
        else:
            break
        b -= 1
        while b > t and all(v is None for v in _row(ws, (l, t, r, b), b)):
            b -= 1
    # Trimmed rows can leave blank edge columns behind.
    used = [c for c in range(l, r + 1) if any(ws.cell(y, c).value is not None for y in range(t, b + 1))]
    return (used[0], t, used[-1], b) if used and not any(overlap(m, box) for m in merges) else (l, t, r, b)


def find_tables(ws):
    """Return ([(box, header depth)], remarks). Remarks are fixed words, never sheet content."""
    points = [(c.column, c.row) for row in ws.iter_rows() for c in row if c.value is not None]
    if not points:
        return [], []
    merges = [(m.min_col, m.min_row, m.max_col, m.max_row) for m in ws.merged_cells.ranges]
    whole = _bounds(points)
    remarks = []

    def result(boxes):
        out = []
        for box in sorted(boxes, key=lambda x: (x[1], x[0])):
            try:
                depth = header_depth(ws, box)
            except ForgeError:
                depth = 1
            out.append((box, depth))
        return out, list(dict.fromkeys(remarks))

    if len(merges) > 1000:
        return result([whole])
    declared = []
    for table in ws.tables.values():
        box = range_boundaries(table.ref)
        valid = all(type(x) is int for x in box) and 1 <= box[0] <= box[2] <= ws.max_column and 1 <= box[1] <= box[3] <= ws.max_row
        if not valid or len(declared) >= MAX_TABLES or any(overlap(box, x) for x in declared):
            declared = []
            break
        declared.append(box)
    if declared and all(any(a <= x <= c and b <= y <= d for a, b, c, d in declared) for x, y in points):
        return result(declared)
    for a, b, c, d in merges:
        if ws.cell(b, a).value is not None:
            points.extend(((a, b), (c, d)))
    groups = []
    _split(points, merges, groups, 64)
    boxes = sorted((_bounds(g) for g in groups), key=lambda x: (x[1], x[0]))
    joined = []
    for box in boxes:
        host = next((i for i, x in enumerate(joined) if _continues(ws, x, box)), None)
        if host is None:
            joined.append(box)
        else:
            joined[host] = (*joined[host][:3], box[3])
    boxes = [x for i, x in enumerate(joined) if not any(overlap(x, y) for y in joined[:i])]
    real = [x for x in boxes if x[3] > x[1]] or boxes
    kept = []
    for box in boxes:
        texts = [v for v in _row(ws, box, box[1]) if v is not None]
        header_only = box[3] == box[1] and len(texts) >= 3 and _named([v if isinstance(v, str) else "" for v in texts])
        if box in real or header_only:
            kept.append(_trim(ws, box, merges, remarks))
        else:
            remarks.append("caption")
    if len(kept) > MAX_TABLES:
        remarks.append("many_tables")
        return result([whole])
    return result(kept)
