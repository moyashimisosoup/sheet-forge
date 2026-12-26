"""M1/M2 prototype: bounded input, independent synthetic output.
No original strings, worksheet names, formulas or ZIP parts are copied.
Only synthetic test data is approved at this stage.
"""
from __future__ import annotations

import io
import os
import re
import stat
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from defusedxml.ElementTree import fromstring
from .opc import check_package

os.environ["OPENPYXL_LXML"] = "False"
os.environ["OPENPYXL_DEFUSEDXML"] = "True"
from openpyxl import Workbook, load_workbook
from openpyxl.utils.cell import coordinate_to_tuple, range_boundaries

MAX_ARCHIVE = 16 * 1024 * 1024
MAX_EXPANDED = 48 * 1024 * 1024
MAX_PART = 16 * 1024 * 1024
MAX_PARTS = 300
MAX_ROWS = 10000
MAX_COLS = 128
MAX_CELLS = 150000
MAX_SHEETS = 20
MAX_LABEL = 512
SAFE_FORMATS = {"General", "0", "0.0", "0.00", "0.000", "#,##0", "#,##0.00", "0%", "0.0%", "0.00%", "yyyy-mm-dd", "yyyy/mm/dd", "m/d", "mm/dd", "h:mm", "hh:mm", "@"}
SHEET_XML = re.compile(r"xl/worksheets/sheet[0-9]+\.xml\Z")
OUTPUT_PART = re.compile(r"(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core)\.xml|xl/(?:workbook\.xml|_rels/workbook\.xml\.rels|styles\.xml|theme/theme1\.xml|worksheets/sheet[0-9]+\.xml))\Z")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

class ForgeError(ValueError):
    """Generic safe error; no source values or paths.

    ``code`` and ``where`` are for the local UI: a fixed word and a (region key, column) pair.
    """
    def __init__(self, message="", *, code="", where=None):
        super().__init__(message)
        self.code = code
        self.where = where

def _check_zip(raw: bytes, *, output: bool = False) -> None:
    if not raw or len(raw) > MAX_ARCHIVE:
        raise ForgeError("Archive size limit")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos = z.infolist()
        if len(infos) > MAX_PARTS or sum(i.file_size for i in infos) > MAX_EXPANDED:
            raise ForgeError("Archive expansion limit")
        names = set()
        tags = {}
        cell_count = 0
        sheet_count = 0
        merged_area = 0
        for i in infos:
            n = i.filename
            if (n in names or n.startswith(("/", "\\")) or "\\" in n
                    or any(p in ("", ".", "..") for p in n.split("/"))
                    or ":" in n or i.flag_bits & 1
                    or stat.S_ISLNK(i.external_attr >> 16)
                    or i.file_size > MAX_PART):
                raise ForgeError("Unsupported archive member")
            names.add(n)
            if output and not OUTPUT_PART.fullmatch(n):
                raise ForgeError("Unexpected output part")
            if n.lower().endswith(("vbaProject.bin".lower(), ".exe")):
                raise ForgeError("Active content unsupported")
            if n.lower().endswith((".xml", ".rels")):
                root = fromstring(z.read(i), forbid_dtd=True, forbid_entities=True, forbid_external=True)
                tags[n] = root.tag
                if output and n.endswith(".rels"):
                    if any(e.get("TargetMode", "").lower() == "external" for e in root):
                        raise ForgeError("External output relation")
                if root.tag == NS + "worksheet":
                    if not SHEET_XML.fullmatch(n):
                        raise ForgeError("Nonstandard worksheet path")
                    sheet_count += 1
                    if sheet_count > MAX_SHEETS:
                        raise ForgeError("Sheet limit")
                    for e in root.iter():
                        if e.tag == NS + "mergeCell":
                            lo_c, lo_r, hi_c, hi_r = range_boundaries(e.attrib["ref"])
                            area = (hi_r-lo_r+1)*(hi_c-lo_c+1)
                            merged_area += area
                            if hi_r > MAX_ROWS or hi_c > MAX_COLS or area>1000 or merged_area>MAX_CELLS:
                                raise ForgeError("Merge range limit")
                        if e.tag == NS + "c":
                            cell_count += 1
                            r, c = coordinate_to_tuple(e.attrib["r"])
                            if r > MAX_ROWS or c > MAX_COLS or cell_count > MAX_CELLS:
                                raise ForgeError("Cell limit")
                        if output and e.tag in {NS+"hyperlink", NS+"drawing", NS+"legacyDrawing"}:
                            raise ForgeError("Unexpected output feature")
        if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
            raise ForgeError("Not a supported workbook")
        try: check_package(z,names,output,tags)
        except Exception: raise ForgeError("Unsupported workbook package structure") from None

@dataclass(frozen=True)
class Column:
    index: int
    kind: str
    number_format: str = "General"

@dataclass(frozen=True)
class Sheet:
    index: int
    columns: tuple[Column, ...]

@dataclass(frozen=True)
class Schema:
    sheets: tuple[Sheet, ...]

    def public_dict(self) -> dict:
        # Generic labels and inferred structure only; human review still required.
        return {"schema_version": 1, "status": "review_required", **asdict(self)}

HEADER_RULES = (
    ("kana", ("フリガナ", "ふりがな", "カナ", "kana")),
    ("name", ("氏名", "姓名", "name")),
    ("email", ("メール", "email", "e-mail")),
    ("phone", ("電話", "phone", "tel")),
    ("address", ("住所", "address")),
    ("id", ("番号", "id", "コード")),
    ("category", ("区分", "分類", "所属", "category")),
)
KINDS = {"kana", "name", "email", "phone", "address", "id", "category", "date", "number", "bool", "text"}

def _kind(header, cells) -> str:
    h = header.casefold() if isinstance(header, str) else ""
    for kind, tokens in HEADER_RULES:
        if any(t.casefold() in h for t in tokens):
            return kind
    types = Counter()
    for cell in cells:
        v = cell.value
        if v is None or cell.data_type == "f":
            continue
        types["bool" if isinstance(v, bool) else "date" if isinstance(v, (date, datetime))
              else "number" if isinstance(v, (int, float)) else "text"] += 1
    return types.most_common(1)[0][0] if types else "text"

def inspect(path: Path) -> Schema:
    """Read only; omit hidden sheets/rows/columns. Row 1 assumed header."""
    try:
        if path.suffix.lower() != ".xlsx":
            raise ForgeError("Only xlsx supported")
        with path.open("rb") as f:
            raw = f.read(MAX_ARCHIVE + 1)
        _check_zip(raw)
        wb = load_workbook(io.BytesIO(raw), read_only=False, data_only=False, keep_links=False, keep_vba=False)
        try:
            sheets = []
            for ws in wb.worksheets:
                if ws.sheet_state != "visible":
                    continue
                if ws.merged_cells.ranges:
                    raise ForgeError("Merged layout not supported yet")
                if ws.max_row > MAX_ROWS or ws.max_column > MAX_COLS or ws.max_row * ws.max_column > MAX_CELLS:
                    raise ForgeError("Grid limit")
                if ws.row_dimensions.get(1) is not None and ws.row_dimensions[1].hidden:
                    raise ForgeError("Hidden header unsupported")
                hidden_cols = set()
                for dim in ws.column_dimensions.values():
                    if dim.hidden:
                        lo, hi = dim.min or 1, dim.max or dim.min or 1
                        hidden_cols.update(range(max(1, lo), min(MAX_COLS, hi) + 1))
                cols = []
                for c in range(1, ws.max_column + 1):
                    if c in hidden_cols:
                        continue
                    cells = [ws.cell(r, c) for r in range(2, ws.max_row + 1)
                             if not (ws.row_dimensions.get(r) and ws.row_dimensions[r].hidden)]
                    header = ws.cell(1, c)
                    if header.value is None and not any(x.value is not None for x in cells):
                        continue
                    kind = _kind(header.value if header.data_type != "f" else None, cells)
                    fmt = next((x.number_format for x in cells if x.value is not None and x.data_type != "f"), "General")
                    cols.append(Column(c, kind, fmt if fmt in SAFE_FORMATS else "General"))
                if cols:
                    sheets.append(Sheet(len(sheets)+1, tuple(cols)))
            if not sheets:
                raise ForgeError("No supported visible table")
            return Schema(tuple(sheets))
        finally:
            wb.close()
    except ForgeError:
        raise
    except Exception:
        raise ForgeError("Unable to inspect workbook") from None

def _value(kind: str, n: int, column: int = 0):
    """Numbers above 1000 are only used to get away from source text, so they also use other fixed parts.

    ``column`` tells the second telephone or mail column of a table from the first.
    """
    if n > 1000 and kind in {"email", "phone", "text"}:
        return {"email": f"user{n}@dummy{column or ''}.test", "phone": f"0000-{column:02d}-{n}", "text": f"Text-{n}"}[kind]
    return {
        "name": lambda: f"架空 太郎{n:04d}",
        "kana": lambda: f"カクウ タロウ{n:04d}",
        "email": lambda: f"user{n:04d}@{f'mail{column + 1}.' if column else ''}example.com",
        "phone": lambda: f"000-{column:04d}-{n:04d}",
        "address": lambda: f"架空市見本町{n}丁目",
        "id": lambda: f"TEST-{n:06d}",
        "category": lambda: f"Group-{(n-1)%3+1}",
        "date": lambda: date(2000, 1, 1) + timedelta(days=n),
        "number": lambda: (n*7)%101,
        "bool": lambda: n%2 == 0,
        "text": lambda: f"Sample-{n:04d}",
    }[kind]()

def generate(schema: Schema, rows: int = 10, overrides: dict[tuple[int,int],str] | None = None) -> bytes:
    """Construct from safe schema only. No source workbook reference."""
    if not isinstance(rows, int) or isinstance(rows, bool) or not 0 <= rows <= 1000:
        raise ForgeError("Synthetic row count limit")
    if not schema.sheets or len(schema.sheets) > MAX_SHEETS:
        raise ForgeError("Sheet limit")
    if sum(len(s.columns)*(rows+1) for s in schema.sheets) > MAX_CELLS:
        raise ForgeError("Output cell limit")
    wb = Workbook()
    wb.remove(wb.active)
    rules = overrides or {}
    valid = {(s.index,c.index) for s in schema.sheets for c in s.columns}
    if not set(rules) <= valid or not set(rules.values()) <= KINDS | {"blank", "remove"}:
        raise ForgeError("Invalid generation rule")
    for pos, s in enumerate(schema.sheets, 1):
        if not s.columns or len(s.columns) > MAX_COLS:
            raise ForgeError("Column limit")
        ws = wb.create_sheet(f"Sheet_{pos:02d}")
        out_c = 0
        for col in s.columns:
            kind = rules.get((s.index,col.index), col.kind)
            if kind == "remove":
                continue
            if kind not in KINDS | {"blank"}:
                raise ForgeError("Unknown type")
            out_c += 1
            ws.cell(1,out_c,f"Field_{out_c:03d}")
            for n in range(1,rows+1):
                if kind == "blank":
                    continue
                cell = ws.cell(n+1,out_c,_value(kind,n))
                if kind == "date":
                    cell.number_format = "yyyy-mm-dd"
                elif col.number_format in SAFE_FORMATS:
                    cell.number_format = col.number_format
        if not out_c:
            raise ForgeError("All columns removed")
    stream = io.BytesIO()
    wb.save(stream)
    wb.close()
    result = stream.getvalue()
    _check_zip(result, output=True)
    return result

def write_new(path: Path, raw: bytes) -> None:
    """Create a file or nothing: never overwrite, never leave a partial file behind."""
    with path.open("xb") as f:
        try:
            f.write(raw)
            f.flush()
        except BaseException:
            f.close()
            path.unlink(missing_ok=True)
            raise

def save_candidate(raw: bytes, path: Path) -> None:
    """Explicit candidate save; never overwrite a file."""
    if path.suffix.lower() != ".xlsx":
        raise ForgeError("Output must be xlsx")
    _check_zip(raw, output=True)
    write_new(path, raw)
