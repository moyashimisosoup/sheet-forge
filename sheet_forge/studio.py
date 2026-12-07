"""Local region-driven prototype. All results are review-required candidates."""
from __future__ import annotations
import io
import re
import unicodedata
from dataclasses import dataclass, field
from collections import Counter
from pathlib import Path
from .core import _check_zip
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries
from .core import (ForgeError, MAX_ARCHIVE, MAX_ROWS, MAX_COLS, MAX_CELLS,
                   MAX_SHEETS, SAFE_FORMATS, KINDS, _kind, _value)

# Pattern symbols: D decimal, U uppercase, L lowercase. Only separators are retained.
PATTERN = re.compile(r"[DUL._/-]{1,32}\Z")
def infer_pattern(values):
    def shape(v):
        if not isinstance(v, str) or not 1 <= len(v) <= 32:
            return None
        p = "".join("D" if c.isascii() and c.isdigit() else "U" if "A" <= c <= "Z"
                    else "L" if "a" <= c <= "z" else c if c in "._/-" else "?" for c in v)
        return p if PATTERN.fullmatch(p) and any(c in p for c in "DUL") else None
    patterns = [shape(v) for v in values]
    return patterns[0] if patterns and patterns[0] and all(p == patterns[0] for p in patterns) else ""

def pattern_value(pattern, n):
    if not PATTERN.fullmatch(pattern) or not any(c in pattern for c in "DUL") or n < 1:
        raise ForgeError("Invalid ID pattern")
    alphabets = {"D":"0123456789","U":"ABCDEFGHIJKLMNOPQRSTUVWXYZ","L":"abcdefghijklmnopqrstuvwxyz"}
    parts = []
    k = n - 1
    for c in reversed(pattern):
        if c in alphabets:
            a = alphabets[c]
            k, j = divmod(k, len(a))
            parts.append(a[j])
        else:
            parts.append(c)
    if k:
        raise ForgeError("ID pattern capacity exceeded")
    return "".join(reversed(parts))

def _normal(v):
    return unicodedata.normalize("NFKC", v).casefold().strip()

def _tokens(v):
    if not isinstance(v, str):
        return set()
    n = _normal(v)
    return {n} if len(n) >= 6 else set()

def _literal(ws, row, col, value):
    cell = ws.cell(row, col, value)
    if isinstance(value, str):
        cell.data_type = "s"
    return cell

def _classify(label, cells):
    kind = _kind(label,cells)
    if kind != "text":
        return kind
    vals = [c.value for c in cells if c.value is not None and c.data_type!="f"]
    if vals and all(isinstance(v,str) for v in vals):
        if all(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",v) for v in vals):
            return "email"
        if all(re.fullmatch(r"0[0-9]{1,4}-[0-9]{1,4}-[0-9]{4}",v) for v in vals):
            return "phone"
        if all(re.search(r"(?:都|道|府|県).*(?:市|区|町|村)",v) for v in vals):
            return "address"
        if infer_pattern(vals) and all(any(c.isdigit() for c in v) for v in vals):
            return "id"
    return kind

def _safe_format(fmt):
    return fmt if fmt in SAFE_FORMATS or re.fullmatch(r"0{2,12}", fmt or "") else "General"

@dataclass(frozen=True)
class Field:
    column: int
    kind: str
    fmt: str
    pattern: str
    width: int
    label: str = field(repr=False)
    bold: bool = False
    align: str = "general"
    border: bool = False
    data_bold: bool = False
    data_align: str = "general"

@dataclass(frozen=True)
class Region:
    sheet: int
    left: int
    top: int
    right: int
    bottom: int
    label: str = field(repr=False)
    fields: tuple[Field, ...] = ()

@dataclass
class Project:
    regions: tuple[Region, ...]
    sensitive: set[str] = field(repr=False)
    headings: set[str] = field(repr=False)

    def schema(self):
        return {"schema_version":2,"status":"review_required","regions":[
            {"sheet":i,"columns":[{"index":f.column-r.left+1,"kind":f.kind,
              "number_format":f.fmt,"id_pattern":f.pattern} for f in r.fields]}
            for i,r in enumerate(self.regions,1)]}

@dataclass(frozen=True)
class Rule:
    kind: str
    pattern: str = ""
    approved_label: bool = False
    link: str = ""

def load_project(path: Path, selections: dict[int,str] | None = None) -> Project:
    """Sheet indices refer to original workbook order, starting at 1.
    One rectangular region per visible sheet; first selected row is header.
    Original labels are held locally, never included in schema by default.
    """
    wb = None
    try:
        if path.suffix.lower() != ".xlsx":
            raise ForgeError("Only xlsx supported")
        with path.open("rb") as f:
            raw = f.read(MAX_ARCHIVE+1)
        _check_zip(raw)
        wb = load_workbook(io.BytesIO(raw), read_only=False, data_only=False, keep_links=False)
        regions, sensitive, headings = [], set(), set()
        if len(wb.worksheets)>MAX_SHEETS:
            raise ForgeError("Sheet limit")
        for key in ("creator","lastModifiedBy","title","subject","description","keywords","category"):
            sensitive.update(_tokens(getattr(wb.properties,key,None)))
        seen = set()
        total = 0
        for idx, ws in enumerate(wb.worksheets,1):
            if ws.max_row > MAX_ROWS or ws.max_column > MAX_COLS:
                raise ForgeError("Grid limit")
            total += ws.max_row * ws.max_column
            if total > MAX_CELLS:
                raise ForgeError("Total grid limit")
            active = ws.sheet_state == "visible" and (selections is None or idx in selections)
            box = None
            if active:
                if selections is None:
                    occupied = [c for row in ws.iter_rows() for c in row if c.value is not None]
                    if occupied:
                        box = (min(c.column for c in occupied),min(c.row for c in occupied),
                               max(c.column for c in occupied),max(c.row for c in occupied))
                else:
                    box = range_boundaries(selections[idx])
                    seen.add(idx)
                    l,t,r,b = box
                    if not all(isinstance(x,int) for x in box) or not (1<=l<=r<=MAX_COLS and 1<=t<=b<=MAX_ROWS) or (r-l+1)*(b-t+1)>MAX_CELLS:
                        raise ForgeError("Invalid selection")
            approved_header_positions = set()
            if box is not None:
                l,t,r,b = box
                if ws.row_dimensions.get(t) and ws.row_dimensions[t].hidden:
                    raise ForgeError("Hidden header")
                hidden = set()
                for dim in ws.column_dimensions.values():
                    if dim.hidden:
                        lo, hi = dim.min or 1, dim.max or dim.min or 1
                        hidden.update(range(max(1,lo),min(MAX_COLS,hi)+1))
                for merge in ws.merged_cells.ranges:
                    if merge.min_col<=r and merge.max_col>=l and merge.min_row<=b and merge.max_row>=t:
                        raise ForgeError("Merged cells intersect selected region")
                fields = []
                for c in range(l,r+1):
                    if c in hidden:
                        continue
                    h = ws.cell(t,c)
                    vals = [ws.cell(j,c) for j in range(t+1,b+1)
                            if not (ws.row_dimensions.get(j) and ws.row_dimensions[j].hidden)]
                    label = h.value if isinstance(h.value,str) and h.data_type!="f" else ""
                    kind = _classify(label, vals)
                    data = [x.value for x in vals if x.value is not None and x.data_type!="f"]
                    pattern = infer_pattern(data) if kind=="id" else ""
                    fmt = next((_safe_format(x.number_format) for x in vals if x.value is not None and x.data_type!="f"),"General")
                    dim = ws.column_dimensions.get(get_column_letter(c))
                    width = max(8,min(40,round(dim.width))) if dim and dim.width else 15
                    sample = next((x for x in vals if x.value is not None),None)
                    def align(cell):
                        a=cell.alignment.horizontal if cell is not None else None
                        return a if a in {"left","center","right","general"} else "general"
                    edges = (h.border.left,h.border.right,h.border.top,h.border.bottom)
                    border = any(e is not None and e.style in {"thin","medium","thick","dotted","dashed","double"} for e in edges)
                    fields.append(Field(c,kind,fmt,pattern,width,label,bool(h.font.bold),align(h),border,
                                        bool(sample.font.bold) if sample else False,align(sample)))
                    if label:
                        approved_header_positions.add((t,c))
                        headings.update(_tokens(label))
                if fields:
                    regions.append(Region(idx,l,t,r,b,ws.title,tuple(fields)))
                    headings.update(_tokens(ws.title))
                else:
                    sensitive.update(_tokens(ws.title))
            else:
                sensitive.update(_tokens(ws.title))
            # Inspect all cells, including omitted and hidden ones, for collision checks.
            for row in ws.iter_rows():
                for c in row:
                    if (c.row,c.column) not in approved_header_positions:
                        sensitive.update(_tokens(c.value))
                    if c.comment:
                        sensitive.update(_tokens(c.comment.text))
                        sensitive.update(_tokens(c.comment.author))
                    if c.hyperlink:
                        sensitive.update(_tokens(c.hyperlink.target))
                    if _safe_format(c.number_format)=="General" and c.number_format!="General":
                        sensitive.update(_tokens(c.number_format))
        if selections is not None and set(selections)!=seen:
            raise ForgeError("Selection references missing or hidden sheet")
        if not regions:
            raise ForgeError("No visible supported region")
        return Project(tuple(regions),sensitive,headings)
    except ForgeError:
        raise
    except Exception:
        raise ForgeError("Unable to inspect selected workbook") from None
    finally:
        if wb is not None:
            wb.close()

def build(project: Project, rows: int, rules: dict[tuple[int,int],Rule] | None = None,
          approved_sheets: set[int] | None = None, *, preserve_coordinates: bool = False) -> tuple[bytes,dict]:
    """Fresh workbook, explicit approvals only. No source data values copied."""
    if type(rows) is not int or not 0<=rows<=1000:
        raise ForgeError("Synthetic row limit")
    rules, approved_sheets = rules or {}, approved_sheets or set()
    keys = {(r.sheet,f.column) for r in project.regions for f in r.fields}
    if not set(rules)<=keys or not approved_sheets<={r.sheet for r in project.regions}:
        raise ForgeError("Unknown rule or sheet")
    if sum((r.right*(r.top+rows) if preserve_coordinates else len(r.fields)*(rows+1)) for r in project.regions)>MAX_CELLS or any(r.top+rows>MAX_ROWS for r in project.regions):
        raise ForgeError("Output cell limit")
    allowed = KINDS|{"blank","remove"}
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = "Sheet Forge"
    approved = set()
    links = {}
    expected = []
    try:
        for i,r in enumerate(project.regions,1):
            title = r.label if r.sheet in approved_sheets else f"Sheet_{i:02d}"
            if r.sheet in approved_sheets:
                approved.update(_tokens(title))
            if title.casefold() in {s.casefold() for s in wb.sheetnames}:
                raise ForgeError("Duplicate output sheet title")
            ws = wb.create_sheet(title)
            outcol = 0
            header_row = r.top if preserve_coordinates else 1
            kept = 0
            for f in r.fields:
                rule = rules.get((r.sheet,f.column),Rule(f.kind,f.pattern))
                if rule.kind not in allowed or (rule.pattern and rule.kind!="id") or (rule.link and rule.kind!="id"):
                    raise ForgeError("Invalid generation rule")
                if rule.kind=="remove":
                    continue
                if rule.link:
                    # Links are synthetic row ordinal groups, not copied original associations.
                    pat = rule.pattern or "UUUU-DDDDDD"
                    if rule.link in links and links[rule.link]!=pat:
                        raise ForgeError("Inconsistent linked ID pattern")
                    links[rule.link]=pat
                kept += 1
                outcol = f.column if preserve_coordinates else outcol+1
                label = f.label if rule.approved_label and f.label else f"Field_{outcol:03d}"
                if rule.approved_label:
                    approved.update(_tokens(label))
                cell = _literal(ws,header_row,outcol,label)
                cell.font = Font(bold=f.bold,color="FFFFFF")
                cell.fill = PatternFill("solid",fgColor="444444")
                cell.alignment = Alignment(vertical="center",horizontal=f.align)
                if f.border:
                    side=Side(style="thin",color="A0A0A0")
                    cell.border=Border(left=side,right=side,top=side,bottom=side)
                ws.column_dimensions[get_column_letter(outcol)].width=f.width
                for n in range(1,rows+1):
                    if rule.kind=="blank":
                        continue
                    v = pattern_value(rule.pattern or ("UUUU-DDDDDD" if rule.link else "UUUU-DDDDDD"),n) if rule.kind=="id" else _value(rule.kind,n)
                    cell = _literal(ws,header_row+n,outcol,v)
                    cell.number_format = "yyyy-mm-dd" if rule.kind=="date" else f.fmt
                    cell.font=Font(bold=f.data_bold)
                    cell.alignment=Alignment(horizontal=f.data_align)
            if not kept:
                raise ForgeError("All columns removed")
            ws.freeze_panes=f"A{header_row+1}"
            expected.append((title,outcol))
        out = io.BytesIO()
        wb.save(out)
        raw = out.getvalue()
    finally:
        wb.close()
    _check_zip(raw,output=True)
    check = load_workbook(io.BytesIO(raw),data_only=False,keep_links=False)
    try:
        if [(s.title,s.max_column) for s in check.worksheets]!=expected:
            raise ForgeError("Output structure mismatch")
        # Only source data collisions and non-approved labels are blocked.
        # Exact normalized comparisons do not prove anonymity.
        blocked = project.sensitive | (project.headings-approved)
        for ws in check.worksheets:
            for v in [ws.title]+[c.value for row in ws.iter_rows() for c in row]:
                if isinstance(v,str):
                    n=_normal(v)
                    if n in blocked:
                        raise ForgeError("Source text collision; candidate blocked")
        for ws in check.worksheets:
            if any(c.data_type=="f" or c.comment or c.hyperlink for row in ws.iter_rows() for c in row):
                raise ForgeError("Unexpected output content")
    finally:
        check.close()
    return raw,{"status":"review_required","sheets":len(expected),"requested_rows":rows,"preserve_coordinates":preserve_coordinates,
                "checks":["fresh_workbook","zip_allowlist","reopened","normalized_exact_text_collision"],
                "limitations":["not anonymous by guarantee","short values and indirect identifiers not audited",
                               "user review mandatory","synthetic fixtures only"]}
