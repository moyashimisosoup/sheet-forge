"""Turn copied spreadsheet cells into a bounded in-memory workbook, and offer results for pasting back.

The clipboard is read only when the user asks for it (Ctrl+V or the button). Nothing is written
to disk. Clipboard content is untrusted: size, grid and XML limits apply before anything is parsed.
"""
from __future__ import annotations
import csv
import html
import io
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from defusedxml.ElementTree import fromstring
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.utils import get_column_letter
from .core import ForgeError, MAX_ARCHIVE, MAX_CELLS, MAX_COLS, MAX_ROWS
from .studio import analyze

SS = "{urn:schemas-microsoft-com:office:spreadsheet}"
NAMED_FORMATS = {"General": "General", "Short Date": "yyyy/mm/dd", "Medium Date": "yyyy/mm/dd", "Long Date": "yyyy/mm/dd",
                 "General Date": "yyyy-mm-dd hh:mm", "Short Time": "hh:mm", "Medium Time": "hh:mm", "Long Time": "hh:mm",
                 "Fixed": "0.00", "Standard": "#,##0.00", "Percent": "0.00%", "Currency": "#,##0", "Euro Currency": "#,##0", "Text": "@",
                 "General Number": "General", "Scientific": "General", "Yes/No": "General", "True/False": "General", "On/Off": "General"}


@dataclass
class Clip:
    """One reading of the clipboard. Only one of the three is used."""
    file: Path | None = None
    sheet_xml: bytes | None = field(default=None, repr=False)
    text: str = field(default="", repr=False)


@dataclass(frozen=True)
class Cell:
    value: object
    fmt: str = "General"
    formula: bool = False


# --- plain text -------------------------------------------------------------------------
def _date(text):
    m = re.fullmatch(r"([0-9]{4})[/\-.年]([0-9]{1,2})[/\-.月]([0-9]{1,2})日?(?:[ T]+([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?)?", text)
    if not m:
        return None
    try:
        day = date(int(m[1]), int(m[2]), int(m[3]))
        if m[4] is None:
            return Cell(day, "yyyy/mm/dd")
        return Cell(datetime.combine(day, time(int(m[4]), int(m[5]), int(m[6] or 0))), "yyyy-mm-dd hh:mm")
    except ValueError:
        return None


def read_value(text):
    """Recover the type a displayed cell most likely had. Leading zeros always stay text."""
    s = text.strip()
    if not s:
        return None
    if re.fullmatch(r"-?(?:0|[1-9][0-9]{0,14})", s):
        return Cell(int(s))
    if re.fullmatch(r"-?(?:0|[1-9][0-9]{0,11})\.[0-9]{1,8}", s):
        places = min(3, len(s.split(".")[1]))
        return Cell(float(s), "0." + "0" * places)
    if re.fullmatch(r"[¥\\￥$]?-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?", s) or re.fullmatch(r"[¥\\￥]-?[0-9]+", s):
        number = float(re.sub(r"[^0-9.\-]", "", s))
        return Cell(int(number) if number.is_integer() else number, "#,##0.00" if "." in s else "#,##0")
    if re.fullmatch(r"-?[0-9]{1,6}(?:\.[0-9]{1,4})?%", s):
        return Cell(float(s[:-1]) / 100, "0.00%" if "." in s else "0%")
    if s in ("TRUE", "FALSE"):
        return Cell(s == "TRUE")
    found = _date(s)
    if found:
        return found
    m = re.fullmatch(r"([01]?[0-9]|2[0-3]):([0-5][0-9])(?::([0-5][0-9]))?", s)
    if m:
        return Cell(time(int(m[1]), int(m[2]), int(m[3] or 0)), "hh:mm")
    return Cell(text)


def grid_from_text(text):
    if len(text) > MAX_ARCHIVE // 2:
        raise ForgeError("Pasted data too large", code="too_large")
    rows = []
    limit = csv.field_size_limit(200_000)
    try:
        for record in csv.reader(io.StringIO(text, newline=""), delimiter="\t"):
            if len(rows) >= MAX_ROWS or len(record) > MAX_COLS or len(rows) * max(1, len(record)) > MAX_CELLS:
                raise ForgeError("Pasted data too large", code="too_large")
            rows.append([read_value(x) for x in record])
    except csv.Error:
        raise ForgeError("Unreadable pasted data", code="not_table") from None
    finally:
        csv.field_size_limit(limit)
    return rows, []


# --- Excel's own clipboard format -------------------------------------------------------
def _a1(formula, row, col):
    """R1C1 to A1. Unusual references are left as they are and later rejected by the formula grammar."""
    def sub(m):
        if m.group(0).startswith('"'):
            return m.group(0)
        def axis(part, here):
            if part is None or part == "":
                return here, False
            return (here + int(part[1:-1]), False) if part.startswith("[") else (int(part), True)
        r, fixed_row = axis(m.group(1), row)
        c, fixed_col = axis(m.group(2), col)
        if not (1 <= r <= MAX_ROWS and 1 <= c <= MAX_COLS):
            raise ValueError("Reference outside pasted cells")
        return ("$" if fixed_col else "") + get_column_letter(c) + ("$" if fixed_row else "") + str(r)
    return re.sub(r'"[^"]*"|(?<![A-Za-z0-9_.])R(\[-?[0-9]{1,6}\]|[0-9]{1,6})?C(\[-?[0-9]{1,6}\]|[0-9]{1,6})?(?![A-Za-z0-9_(])', sub, formula)


def _typed(kind, text, fmt):
    if kind == "Number":
        number = float(text)
        return Cell(int(number) if number.is_integer() and abs(number) < 10**15 else number, fmt)
    if kind == "Boolean":
        return Cell(text.strip() == "1")
    if kind == "DateTime":
        value = datetime.fromisoformat(text.strip()[:19])
        if value.year < 1901:
            return Cell(value.time(), "hh:mm")
        if value.time() == time():
            return Cell(value.date(), fmt if fmt != "General" else "yyyy/mm/dd")
        return Cell(value, "yyyy-mm-dd hh:mm")
    if kind == "Error":
        return None
    return Cell(text, "@" if fmt == "@" else "General")


def _number_formats(root):
    """Format per style id. A style without its own number format takes its parent's, then the workbook default."""
    formats = {}
    for style in root.iter(SS + "Style"):  # parents always come first
        number = style.find(SS + "NumberFormat")
        if number is not None:
            fmt = number.get(SS + "Format", "General")
            fmt = NAMED_FORMATS.get(fmt, fmt)
        else:
            fmt = formats.get(style.get(SS + "Parent", "Default"), "General")
        formats[style.get(SS + "ID")] = fmt
    return formats


def _column_styles(table):
    styles, last = {}, 0
    for column in table.findall(SS + "Column"):
        c = int(column.get(SS + "Index", last + 1))
        span = int(column.get(SS + "Span", 0))
        if c <= last or span < 0:
            raise ValueError("Invalid column order")
        if column.get(SS + "StyleID"):
            for i in range(c, min(c + span, MAX_COLS) + 1):
                styles[i] = column.get(SS + "StyleID")
        last = c + span
    return styles


def grid_from_sheet_xml(raw):
    if len(raw) > MAX_ARCHIVE:
        raise ForgeError("Pasted data too large", code="too_large")
    root = fromstring(raw.split(b"\0", 1)[0], forbid_dtd=True, forbid_entities=True, forbid_external=True)
    if root.tag != SS + "Workbook":
        raise ValueError("Unexpected clipboard document")
    formats = _number_formats(root)
    table = root.find(f"{SS}Worksheet/{SS}Table")
    if table is None:
        raise ValueError("No table on clipboard")
    columns = _column_styles(table)
    rows, merges, last, hidden, used = [], [], 0, 0, 0
    for row in table.findall(SS + "Row"):
        position = int(row.get(SS + "Index", last + 1))
        span = int(row.get(SS + "Span", 0))  # further empty rows written as one element
        if position <= last or span < 0:
            raise ValueError("Invalid row order")
        if position + span > MAX_ROWS:
            raise ForgeError("Pasted data too large", code="too_large")
        last = position + span
        if row.get(SS + "Hidden") == "1":
            hidden += 1 + span  # rows the user cannot see are left out, without leaving a gap
            continue
        r = position - hidden
        while len(rows) < r:
            rows.append([])
        line, c = rows[r - 1], 0
        for cell in row.findall(SS + "Cell"):
            c = int(cell.get(SS + "Index", c + 1))
            across, down = int(cell.get(SS + "MergeAcross", 0)), int(cell.get(SS + "MergeDown", 0))
            if not (1 <= c and 0 <= across and 0 <= down and c + across <= MAX_COLS and r + down <= MAX_ROWS):
                raise ForgeError("Pasted data too large", code="too_large")
            used += 1
            if used > MAX_CELLS:
                raise ForgeError("Pasted data too large", code="too_large")
            data = cell.find(SS + "Data")
            fmt = formats.get(cell.get(SS + "StyleID") or row.get(SS + "StyleID") or columns.get(c) or table.get(SS + "StyleID") or "Default", "General")
            while len(line) < c:
                line.append(None)
            formula = cell.get(SS + "Formula")
            if formula:
                try:
                    line[c - 1] = Cell(_a1(formula, r, c), fmt, True)
                except ValueError:
                    line[c - 1] = Cell("=0", fmt, True)
            elif data is not None and "".join(data.itertext()) != "":
                line[c - 1] = _typed(data.get(SS + "Type"), "".join(data.itertext()), fmt)
            if across or down:
                merges.append((r, c, r + down, c + across))
            c += across
    return rows, merges


def grid(clip):
    if clip.sheet_xml:
        try:
            rows, merges = grid_from_sheet_xml(clip.sheet_xml)
            if any(c is not None for row in rows for c in row):
                return rows, merges
        except ForgeError:
            raise
        except Exception:
            pass  # Fall back to the plain text of the same selection.
    return grid_from_text(clip.text)


def project_from_grid(rows, merges=(), *, headings=True):
    """Same analysis as a file. ``headings=False`` puts neutral names above data copied without a heading row."""
    width = max((len(r) for r in rows), default=0)
    filled = [c for row in rows for c in row if c is not None]
    if len(filled) < 2 or (len(rows) < 2 and headings):
        raise ForgeError("No table on clipboard", code="not_table")
    if (len(rows) + 1) * width > MAX_CELLS:
        raise ForgeError("Pasted data too large", code="too_large")
    shift = 0 if headings else 1
    book = Workbook()
    try:
        sheet = book.active
        sheet.title = "貼り付けた表"
        if not headings:
            for c in range(1, width + 1):
                sheet.cell(1, c, f"項目{c}")
        for r, row in enumerate(rows, 1 + shift):
            for c, item in enumerate(row, 1):
                if item is None:
                    continue
                value = item.value
                if isinstance(value, str) and not item.formula:
                    value = ILLEGAL_CHARACTERS_RE.sub("", value)[:32767]
                cell = sheet.cell(r, c)
                if item.formula and shift:
                    continue  # Row numbers moved; a formula column without headings becomes numbers.
                cell.value = value
                if isinstance(value, str) and not item.formula:
                    cell.data_type = "s"
                cell.number_format = item.fmt
        for a, b, c, d in merges:
            sheet.merge_cells(start_row=a + shift, start_column=b, end_row=c + shift, end_column=d)
        if headings:
            return analyze(book, auto=True)
        return analyze(book, {1: f"A1:{get_column_letter(width)}{len(rows) + 1}"}, {1: 1}, auto=True)
    finally:
        book.close()


# --- result for pasting back ------------------------------------------------------------
def _plain(value, fmt):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        return value.strftime("%Y/%m/%d %H:%M" if value.time() != time() or "h" in fmt else "%Y/%m/%d")
    if isinstance(value, date):
        return value.strftime("%Y/%m/%d")
    if isinstance(value, time):
        return value.strftime("%H:%M")
    return str(value)


def for_clipboard(rows):
    """(tab separated text, HTML table). ``rows`` holds openpyxl cells or None.

    Text that a spreadsheet could read as a formula gets a leading apostrophe. Formulas the program
    generated are given as they are; they only refer to cells of the original sheet position.
    """
    lines, body = [], []
    for row in rows:
        line, out = [], []
        for cell in row:
            value, fmt = (None, "") if cell is None else (cell.value, cell.number_format)
            text = _plain(value, fmt)
            words = isinstance(value, str) and cell.data_type != "f"
            if words and text[:1] in ("=", "+", "-", "@"):
                text = "'" + text
            line.append('"' + text.replace('"', '""') + '"' if any(x in text for x in '\t\n\r"') else text)
            style = ' style="mso-number-format:\'\\@\'"' if words else ""
            out.append(f"<td{style}>{html.escape(text).replace(chr(10), '<br>')}</td>")
        lines.append("\t".join(line))
        body.append("<tr>" + "".join(out) + "</tr>")
    return "\r\n".join(lines) + "\r\n", "<table>" + "".join(body) + "</table>"


def cf_html(fragment):
    """Wrap a fragment in the byte-offset header required by the HTML clipboard format."""
    head = "Version:0.9\r\nStartHTML:{:010d}\r\nEndHTML:{:010d}\r\nStartFragment:{:010d}\r\nEndFragment:{:010d}\r\n"
    before, after = b"<html><body><!--StartFragment-->", b"<!--EndFragment--></body></html>"
    data = fragment.encode("utf-8")
    start = len(head.format(0, 0, 0, 0))
    first = start + len(before)
    return head.format(start, first + len(data) + len(after), first, first + len(data)).encode("ascii") + before + data + after


# --- Windows clipboard ------------------------------------------------------------------
CF_UNICODETEXT, CF_HDROP = 13, 15


def _api():
    import ctypes
    from ctypes import wintypes as w
    user, kernel, shell = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("shell32")
    user.OpenClipboard.argtypes = [w.HWND]
    user.GetClipboardData.argtypes, user.GetClipboardData.restype = [w.UINT], w.HANDLE
    user.SetClipboardData.argtypes, user.SetClipboardData.restype = [w.UINT, w.HANDLE], w.HANDLE
    user.RegisterClipboardFormatW.argtypes, user.RegisterClipboardFormatW.restype = [w.LPCWSTR], w.UINT
    user.IsClipboardFormatAvailable.argtypes = [w.UINT]
    for name in ("GlobalLock", "GlobalAlloc", "GlobalFree"):
        getattr(kernel, name).restype = ctypes.c_void_p
    kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = kernel.GlobalFree.argtypes = kernel.GlobalSize.argtypes = [ctypes.c_void_p]
    kernel.GlobalAlloc.argtypes = [w.UINT, ctypes.c_size_t]
    kernel.GlobalSize.restype = ctypes.c_size_t
    shell.DragQueryFileW.argtypes = [ctypes.c_void_p, w.UINT, w.LPWSTR, w.UINT]
    return ctypes, user, kernel, shell


class _Open:
    def __init__(self, owner):
        self.owner = owner

    def __enter__(self):
        import time as clock
        self.api = _api()
        for _ in range(10):
            if self.api[1].OpenClipboard(self.owner):
                return self.api
            clock.sleep(0.03)
        raise ForgeError("Clipboard busy", code="clipboard_busy")

    def __exit__(self, *exc):
        self.api[1].CloseClipboard()


def read_clipboard(owner=None):
    if os.name != "nt":
        raise ForgeError("Windows only")
    with _Open(owner) as (ctypes, user, kernel, shell):
        def data(fmt):
            handle = user.GetClipboardData(fmt) if user.IsClipboardFormatAvailable(fmt) else None
            if not handle:
                return b""
            size = kernel.GlobalSize(handle)
            if size > MAX_ARCHIVE:
                raise ForgeError("Pasted data too large", code="too_large")
            pointer = kernel.GlobalLock(handle)
            if not pointer:
                return b""
            try:
                return ctypes.string_at(pointer, size)
            finally:
                kernel.GlobalUnlock(handle)
        if user.IsClipboardFormatAvailable(CF_HDROP):
            handle = user.GetClipboardData(CF_HDROP)
            if handle and shell.DragQueryFileW(handle, 0xFFFFFFFF, None, 0) == 1:
                buffer = ctypes.create_unicode_buffer(32768)
                if shell.DragQueryFileW(handle, 0, buffer, 32768):
                    return Clip(file=Path(buffer.value))
            raise ForgeError("Copy one file", code="one_file")
        xml = data(user.RegisterClipboardFormatW("XML Spreadsheet"))
        text = data(CF_UNICODETEXT).decode("utf-16-le", "replace").split("\0", 1)[0]
        return Clip(sheet_xml=xml or None, text=text)


def write_clipboard(text, fragment, owner):
    with _Open(owner) as (ctypes, user, kernel, _):
        if not user.EmptyClipboard():
            raise ForgeError("Clipboard busy", code="clipboard_busy")
        for fmt, raw in ((CF_UNICODETEXT, text.encode("utf-16-le") + b"\0\0"), (user.RegisterClipboardFormatW("HTML Format"), cf_html(fragment) + b"\0")):
            handle = kernel.GlobalAlloc(0x0002, len(raw))
            pointer = kernel.GlobalLock(handle) if handle else None
            if not pointer:
                raise ForgeError("Clipboard busy", code="clipboard_busy")
            ctypes.memmove(pointer, raw, len(raw))
            kernel.GlobalUnlock(handle)
            if not user.SetClipboardData(fmt, handle):
                kernel.GlobalFree(handle)
                raise ForgeError("Clipboard busy", code="clipboard_busy")
