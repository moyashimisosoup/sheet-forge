"""Local region-driven prototype. All results are review-required candidates."""
from __future__ import annotations
import io
import re
import unicodedata
import zipfile
from dataclasses import replace
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, time, timedelta
import math
from collections import Counter
from pathlib import Path
from .core import _check_zip
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries
from .audit import TextAudit
from .generators import EXTRA_KINDS, parameters, varied
from .inference import classify, simple_format, whose, written
from .relations import compute, relations
from .layout import find_tables, header_doubt, header_text, overlap as _overlap, header_depth as _header_depth
from .styles import SafeStyle, capture, apply, apply_like, height
from .formula import template,translate
from .version import NAME
from .core import (ForgeError, MAX_ARCHIVE, MAX_ROWS, MAX_COLS, MAX_CELLS,
                   MAX_SHEETS, MAX_LABEL, SAFE_FORMATS, KINDS, _value)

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
    return {n} if n else set()

# Fixed names this program invents. They cannot carry source text, even if the source happens to use them.
PLACEHOLDER=re.compile(r"Field_[0-9]{3}|Sheet_[0-9]{2}|GroupHeader_[1-5]_[0-9]{3}|Group-[0-9]{1,2}")
def _placeholder(value):
    return PLACEHOLDER.fullmatch(value) is not None

def column_groups(columns):
    """{column: 0, 1, ...} so that a guardian is not the same invented person as the pupil, nor a fax number the telephone.

    ``columns`` holds (column, rule, heading). A reading belongs to the name with the same words around it, else to the last name.
    """
    found,people,seen={},{},{"phone":0,"email":0}
    last=0
    for column,rule,label in columns:
        if rule.kind in seen:
            found[column]=seen[rule.kind]
            seen[rule.kind]+=1
        elif rule.kind in ("name","kana"):
            who=whose(label) if rule.approved_label else column  # Nothing is known about a column whose heading is hidden.
            if rule.kind=="name" or who in people:last=people.setdefault(who,len(people))
            found[column]=last
    return found

def _literal(ws, row, col, value):
    cell = ws.cell(row, col, value)
    if isinstance(value, str):
        cell.data_type = "s"
    return cell

def _safe_format(fmt):
    return simple_format(fmt,SAFE_FORMATS)

def _plain_format(fmt):
    return fmt in SAFE_FORMATS or bool(re.fullmatch(r"0{2,12}",fmt or ""))

NUMBER_FORMATS={"General","0","0.0","0.00","0.000","#,##0","#,##0.00","0%","0.0%","0.00%"}
DATE_FORMATS={"yyyy-mm-dd","yyyy/mm/dd","m/d","mm/dd"}
def output_format(kind,fmt,params,numeric_id):
    if kind=="serial":return fmt if fmt in {"General","0"} or re.fullmatch(r"0{2,12}",fmt) else "General"
    if kind=="derived":return fmt if fmt in NUMBER_FORMATS and not fmt.endswith("%") else "General"
    if kind=="number":
        if params:
            if fmt==("#,##0" if not params[2] else "#,##0."+"0"*params[2]) and fmt in NUMBER_FORMATS:return fmt
            return "0"+("."+"0"*params[2] if params[2] else "")
        return fmt if fmt in NUMBER_FORMATS or re.fullmatch(r"0{2,12}",fmt) else "General"
    if kind=="id":return fmt if numeric_id and re.fullmatch(r"0{2,12}",fmt) else "General" if numeric_id else "@"
    if kind=="date":return fmt if fmt in DATE_FORMATS else "yyyy-mm-dd"
    if kind=="datetime":return "yyyy-mm-dd hh:mm"
    if kind=="time":return "hh:mm"
    if kind in {"retain","blank"}:return fmt
    if kind in {"sum","bool"}:return "General"
    if kind=="formula":return fmt if fmt in NUMBER_FORMATS else "General"
    return "@"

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
    category_count: int = 3
    numeric_id: bool = False
    list_validation: bool = False
    retained_values: tuple = field(default=(),repr=False)
    retention_safe: bool = False
    header_style: SafeStyle = field(default_factory=SafeStyle)
    data_style: SafeStyle = field(default_factory=SafeStyle)
    formula_template: tuple | None = field(default=None,repr=False)
    # Local evidence for the UI and the ID generator. Never exported.
    options: tuple = ()
    own_numbers: frozenset = field(default=frozenset(),repr=False)
    derived: str = ""  # "sum,B,C" when the column follows from others

@dataclass(frozen=True)
class Region:
    sheet: int
    left: int
    top: int
    right: int
    bottom: int
    label: str = field(repr=False)
    fields: tuple[Field, ...] = ()
    header_depth: int = 1
    merges: tuple[tuple[int,int,int,int], ...] = ()
    visible_rows: int = 0
    preview: tuple = field(default=(),repr=False)
    region_id: int = 0
    header_heights: tuple[int,...] = ()
    data_height: int = 15
    header_doubt: bool = False

    @property
    def key(self):
        return self.region_id or self.sheet

@dataclass
class Project:
    regions: tuple[Region, ...]
    sensitive: set[str] = field(repr=False)
    headings: set[str] = field(repr=False)
    numeric_source: set[int] = field(default_factory=set,repr=False)
    notices: frozenset[str] = field(default_factory=frozenset,repr=False)
    # Source strings outside a table body that coincide with that table's own headings.
    heading_overlaps: set[str] = field(default_factory=set,repr=False)
    remarks: tuple[str, ...] = ()
    # Where a blocking word was found. For the local screen only; never exported.
    decision_places: tuple[str, ...] = field(default=(),repr=False)

    def schema(self):
        return {"schema_version":4,"status":"review_required","regions":[
            {"sheet":list(dict.fromkeys(x.sheet for x in self.regions)).index(r.sheet)+1,"region":i,"header_depth":r.header_depth,
              "merges":[[a-r.left+1,b-r.top+1,c-r.left+1,d-r.top+1] for a,b,c,d in r.merges],
              "columns":[{"index":f.column-r.left+1,"kind":f.kind,
              "number_format":f.fmt,"id_pattern":f.pattern,"numeric_id":f.numeric_id,
              "synthetic_category_count":f.category_count if f.kind=="category" else None} for f in r.fields]}
            for i,r in enumerate(self.regions,1)]}

@dataclass(frozen=True)
class Rule:
    kind: str
    pattern: str = ""
    approved_label: bool = False
    link: str = ""
    category_count: int = 0
    link_role: str = "row"
    blank_every: int = 0
    approved_retention: bool = False
    parameters: str = ""
    approved_formula: bool = False
    offset: int = 0

def _retainable(cell):
    v=cell.value
    if cell.data_type in {"f","e"}:return False
    if v is None or type(v) is bool:return True
    if type(v) is str:return len(v)<=512 and not any(ord(c)<32 and c not in "\t\n\r" for c in v)
    if type(v) is int:return abs(v)<10**15
    if type(v) is float:return math.isfinite(v) and abs(v)<10**15
    if type(v) in (date,datetime,time,timedelta):return getattr(v,"tzinfo",None) is None
    return False

def scan_layouts(path: Path, *, proposals=False):
    """Local, bounded recovery screen when automatic table inference cannot proceed."""
    wb=None
    try:
        if path.suffix.lower()!=".xlsx": raise ForgeError("Only xlsx supported")
        with path.open("rb") as f: raw=f.read(MAX_ARCHIVE+1)
        _check_zip(raw)
        wb=load_workbook(io.BytesIO(raw),read_only=False,data_only=False,keep_links=False)
        if len(wb.worksheets)>MAX_SHEETS: raise ForgeError("Sheet limit")
        result=[]
        total=0
        for i,ws in enumerate(wb.worksheets,1):
            total+=ws.max_row*ws.max_column
            if ws.max_row>MAX_ROWS or ws.max_column>MAX_COLS or total>MAX_CELLS: raise ForgeError("Grid limit")
            if ws.sheet_state=="visible":
                result.append((i,ws.title,_propose_regions(ws) if proposals else ws.calculate_dimension()))
        return result
    except Exception:
        raise ForgeError("Unable to inspect workbook layout") from None
    finally:
        if wb is not None: wb.close()

def _propose_regions(ws):
    """Suggestions only; never applied without explicit range confirmation."""
    tables,_=find_tables(ws)
    if not tables:return [(ws.calculate_dimension(),1)]
    return [(f"{get_column_letter(a)}{b}:{get_column_letter(c)}{d}",depth) for (a,b,c,d),depth in tables]

def _decision_marker(value):
    if not isinstance(value,str):return False
    n=re.sub(r"\s+","",_normal(value))
    return any(x in n for x in ("合否判定","合否基準","合否結果","入学選考","入試判定","入試合否"))

def _decision_places(wb, limit=50):
    """Tell the user which sheet and cell to look at, without repeating the text itself."""
    found=[]
    for name,d in wb.defined_names.items():
        if _decision_marker(name) or _decision_marker(getattr(d,"attr_text",None)):found.append("名前の定義")
    for ws in wb.worksheets:
        sheet=f"シート「{ws.title}」"+("" if ws.sheet_state=="visible" else "（非表示）")
        if _decision_marker(ws.title):found.append(sheet+"の名前")
        for row in ws.iter_rows():
            for c in row:
                if _decision_marker(c.value):found.append(f"{sheet}の{c.coordinate}")
                if c.comment and _decision_marker(c.comment.text):found.append(f"{sheet}の{c.coordinate}のコメント")
                if len(found)>=limit:return tuple(dict.fromkeys(found))
    return tuple(dict.fromkeys(found))

def _sensitive_heading(label):
    n=_normal(label)
    return any(x in n for x in ("社外秘","部外秘","極秘","内部限定","confidential","restricted","パスワード","password","api key","アクセストークン")) or bool(re.search(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?:0[0-9]{1,4}[- ]?)[0-9]{2,4}[- ][0-9]{4}",n))

BUSINESS_WORDS=("原価率","利益率","独自判定条件","未公開製品")
def internal_heading(value):
    """Words that mark a heading as organisation-internal. A prompt to look, not a classification."""
    return _sensitive_heading(value) or any(x in _normal(value) for x in BUSINESS_WORDS)

def _heading_notices(value, notices):
    if _decision_marker(value):notices.add("decision_block")
    if _sensitive_heading(value):notices.add("labels")
    if any(x in _normal(value) for x in BUSINESS_WORDS):notices.add("business_rules")

def load_project(path: Path, selections: dict[int,str | list[str]] | None = None,
                 header_depths: dict[int,int | list[int]] | None = None, *, auto: bool = False) -> Project:
    """Sheet indices refer to original workbook order, starting at 1.
    Up to eight explicitly selected non-overlapping regions per visible sheet; up to five header rows.
    Original labels are held locally, never included in schema by default.
    ``auto`` detects tables, skips captions and total rows, and tolerates merges inside data.
    """
    wb = None
    try:
        if path.suffix.lower() != ".xlsx":
            raise ForgeError("Only xlsx supported")
        with path.open("rb") as f:
            raw = f.read(MAX_ARCHIVE+1)
        _check_zip(raw)
        wb = load_workbook(io.BytesIO(raw), read_only=False, data_only=False, keep_links=False)
        notices=set()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names=z.namelist()
            if any(n.startswith("xl/externalLinks/") or n.endswith(".rels") and b'TargetMode="External"' in z.read(n) for n in names):
                notices.add("external")
            if any(n.startswith(("xl/pivot","xl/connections","xl/queryTables","xl/drawings/","xl/media/","xl/embeddings/","customXml/")) for n in names):
                notices.add("embedded")
        return analyze(wb,selections,header_depths,auto=auto,notices=notices)
    except ForgeError:
        raise
    except Exception:
        raise ForgeError("Unable to inspect selected workbook") from None
    finally:
        if wb is not None:
            wb.close()

def analyze(wb, selections=None, header_depths=None, *, auto=False, notices=()):
    """Inspect an already opened, already bounded workbook. Shared by files and pasted cells."""
    try:
        regions, sensitive, headings = [], set(), set()
        numeric_source=set()
        notices=set(notices)
        remarks=[]
        heading_overlaps=set()
        pending_overlaps=[]
        if auto and selections is None:
            selections,header_depths,remarks=_auto_selection(wb)
        if wb.defined_names: notices.add("defined_names")
        if any(_decision_marker(n) or _decision_marker(getattr(d,"attr_text",None)) for n,d in wb.defined_names.items()):notices.add("decision_block")
        header_depths=header_depths or {}
        if len(wb.worksheets)>MAX_SHEETS:
            raise ForgeError("Sheet limit")
        for key in ("creator","lastModifiedBy","title","subject","description","keywords","category"):
            sensitive.update(_tokens(getattr(wb.properties,key,None)))
        seen = set()
        total = 0
        selected_area=0
        next_region_id=MAX_SHEETS+1
        for idx, ws in enumerate(wb.worksheets,1):
            if ws.max_row > MAX_ROWS or ws.max_column > MAX_COLS:
                raise ForgeError("Grid limit")
            total += ws.max_row * ws.max_column
            if total > MAX_CELLS:
                raise ForgeError("Total grid limit")
            if ws.sheet_state!="visible" or any(d.hidden for d in ws.row_dimensions.values()) or any(d.hidden for d in ws.column_dimensions.values()):notices.add("hidden")
            if ws.data_validations.dataValidation:notices.add("choices")
            if len(ws.conditional_formatting):notices.add("conditional")
            _heading_notices(ws.title,notices)
            active = ws.sheet_state == "visible" and (selections is None or idx in selections)
            boxes=[]
            if active:
                if selections is None:
                    occupied=[c for row in ws.iter_rows() for c in row if c.value is not None]
                    if occupied:
                        boxes=[(min(c.column for c in occupied),min(c.row for c in occupied),
                                max(c.column for c in occupied),max(c.row for c in occupied))]
                else:
                    chosen=selections[idx]
                    chosen=[chosen] if isinstance(chosen,str) else chosen
                    if not isinstance(chosen,(list,tuple)) or not 1<=len(chosen)<=8:
                        raise ForgeError("Select one to eight regions per sheet")
                    for item in chosen:
                        if not isinstance(item,str):raise ForgeError("Invalid selection")
                        box=range_boundaries(item)
                        l,t,r,b=box
                        if not all(isinstance(x,int) for x in box) or not (1<=l<=r<=min(MAX_COLS,ws.max_column) and 1<=t<=b<=min(MAX_ROWS,ws.max_row)):
                            raise ForgeError("Invalid selection")
                        if any(_overlap(box,prior) for prior in boxes):
                            raise ForgeError("Overlapping source regions")
                        boxes.append(box)
                    seen.add(idx)
            approved_header_positions=set()
            depth_specs=header_depths.get(idx)
            depth_specs=[depth_specs]*len(boxes) if type(depth_specs) is int or depth_specs is None else depth_specs
            if not isinstance(depth_specs,(list,tuple)) or len(depth_specs)!=len(boxes):
                raise ForgeError("Invalid header depths")
            for ordinal,(box,depth) in enumerate(zip(boxes,depth_specs)):
                l,t,r,b=box
                selected_area+=(r-l+1)*(b-t+1)
                if selected_area>MAX_CELLS or len(regions)>=64:raise ForgeError("Selected area limit")
                region_id=idx if ordinal==0 else next_region_id
                if ordinal:next_region_id+=1
                if depth is None:depth=_header_depth(ws,box)
                if type(depth) is not int or not 1<=depth<=5 or t+depth-1>b:
                    raise ForgeError("Invalid header depth")
                leaf=t+depth-1
                if any(ws.row_dimensions.get(j) and ws.row_dimensions[j].hidden for j in range(t,leaf+1)):
                    raise ForgeError("Hidden header")
                hidden = set()
                for dim in ws.column_dimensions.values():
                    if dim.hidden:
                        lo, hi = dim.min or 1, dim.max or dim.min or 1
                        hidden.update(range(max(1,lo),min(MAX_COLS,hi)+1))
                merges=[]
                for merge in ws.merged_cells.ranges:
                    a,m,c,n=merge.min_col,merge.min_row,merge.max_col,merge.max_row
                    if a<=r and c>=l and m<=b and n>=t:
                        if auto and l<=a<=c<=r and leaf<m<=n<=b:
                            if "data_merges" not in remarks:remarks.append("data_merges")
                            continue
                        if not (l<=a<=c<=r and t<=m<=n<=leaf) or (n==leaf and c>a):
                            raise ForgeError("Only bounded header merges supported; select a different region")
                        if any(j in hidden for j in range(a,c+1)):
                            raise ForgeError("Merge intersects hidden column")
                        merges.append((a,m,c,n))
                fields = []
                heads=[];bodies=[];body_text=set()
                for c in range(l,r+1):
                    if c in hidden:
                        for j in range(leaf+1,b+1):body_text.update(_tokens(ws.cell(j,c).value))
                        continue
                    h = ws.cell(leaf,c)
                    for a,m,z,n in merges:
                        if a==z==c and n==leaf: h=ws.cell(m,c)
                    vals = [ws.cell(j,c) for j in range(leaf+1,b+1)
                            if not (ws.row_dimensions.get(j) and ws.row_dimensions[j].hidden)]
                    label = header_text(h)
                    heads.append(h.value if h.data_type not in ("f","e") else None)
                    for j in range(leaf+1,b+1):body_text.update(_tokens(ws.cell(j,c).value))
                    _heading_notices(label,notices)
                    data = [x.value for x in vals if x.value is not None and x.data_type!="f"]
                    bodies.append(data)
                    shape = infer_pattern(data)
                    kind, options = classify(label, vals, shape)
                    kept_formula = template(vals,set(range(l,r+1))-hidden,c)
                    if kept_formula: kind, options = "number", ()
                    typed = None if kept_formula else written(label, vals)
                    pattern = shape if "id" in (kind,*options) else ""
                    fmt = next((_safe_format(x.number_format) for x in vals if x.value is not None),"General")
                    if typed and typed[0]==kind: fmt=typed[1]
                    numeric_id="id" in (kind,*options) and bool(data) and all(type(v) in (int,float) and 0<=v<10**15 and int(v)==v for v in data)
                    if numeric_id:
                        digits=len(fmt) if re.fullmatch(r"0{2,12}",fmt) else max(len(str(int(v))) for v in data)
                        pattern="D"*max(1,digits)
                    distinct=len({_normal(v) if isinstance(v,str) else str(v) for v in data})
                    # Read only the cardinality of a literal inline list. Never carry source choices.
                    list_count=0
                    for dv in ws.data_validations.dataValidation:
                        formula=dv.formula1
                        if dv.type!="list" or not isinstance(formula,str) or len(formula)>255 or not formula.startswith('"') or not formula.endswith('"') or '"' in formula[1:-1]:
                            continue
                        if any(a.min_col<=c<=a.max_col and a.min_row<=b and a.max_row>=leaf+1 for a in dv.sqref.ranges):
                            choices=formula[1:-1].split(",")
                            if all(choices) and 1<=len(set(choices))<=32:
                                list_count=max(list_count,len(set(choices)))
                                sensitive.update(v for x in choices for v in _tokens(x))
                    if list_count and kind in {"text","category"}: kind, options = "category", ()
                    count=list_count or (max(1,min(32,distinct)) if kind=="category" and distinct else 3)
                    dim = ws.column_dimensions.get(get_column_letter(c))
                    width = max(8,min(40,round(dim.width))) if dim and dim.width else 15
                    sample = next((x for x in vals if x.value is not None),None)
                    def align(cell):
                        a=cell.alignment.horizontal if cell is not None else None
                        return a if a in {"left","center","right","general"} else "general"
                    edges = (h.border.left,h.border.right,h.border.top,h.border.bottom)
                    border = any(e is not None and e.style in {"thin","medium","thick","dotted","dashed","double"} for e in edges)
                    safe = all(_retainable(x) for x in vals)
                    fields.append(Field(c,kind,fmt,pattern,width,label,bool(h.font.bold),align(h),border,
                                        bool(sample.font.bold) if sample else False,align(sample),count,numeric_id,bool(list_count),
                                        tuple(x.value for x in vals) if safe else (),
                                        safe,capture(h,True),capture(sample),kept_formula,options,
                                        frozenset(int(v) for v in data if type(v) in (int,float) and 0<=v<10**15 and int(v)==v)))
                    if label:
                        approved_header_positions.add((h.row,h.column))
                        headings.update(_tokens(label))
                if fields:
                    body=[j for j in range(leaf+1,b+1) if not (ws.row_dimensions.get(j) and ws.row_dimensions[j].hidden)]
                    follows=relations([(f.column,f.label,[ws.cell(j,f.column).value for j in body]) for f in fields
                                       if f.kind=="number" and not f.options and not f.formula_template and not f.fmt.endswith("%")])
                    fields=[replace(f,derived=follows.get(f.column,"")) for f in fields]
                    # A heading that also occurs in its own table body may be a misread data row: keep blocking it.
                    # The same words elsewhere (another sheet, a caption, a summary) reveal nothing new.
                    own=TextAudit(body_text)
                    cleared=[_normal(f.label) for f in fields if f.label and not own.matches(_normal(f.label))]
                    if not own.matches(_normal(ws.title)):cleared.append(_normal(ws.title))
                    pending_overlaps.append((cleared,body_text))
                    regions.append(Region(idx,l,t,r,b,ws.title,tuple(fields),depth,tuple(sorted(merges)),
                                          sum(not (ws.row_dimensions.get(j) and ws.row_dimensions[j].hidden) for j in range(leaf+1,b+1)),
                                          tuple((j,tuple((str(ws.cell(j,f.column).value)[:160] if ws.cell(j,f.column).value is not None else "") for f in fields)) for j in range(t,min(b,t+29)+1) if not (ws.row_dimensions.get(j) and ws.row_dimensions[j].hidden)),region_id,
                                          tuple(height(ws.row_dimensions[j].height if j in ws.row_dimensions else None) for j in range(t,leaf+1)),
                                          height(ws.row_dimensions[leaf+1].height if leaf+1 in ws.row_dimensions else None),
                                          header_doubt(heads,bodies,any(x.sheet==idx and x.bottom<t and x.left<=r and l<=x.right for x in regions))))
                    headings.update(_tokens(ws.title))
                else:
                    sensitive.update(_tokens(ws.title))
            if not any(r.sheet==idx for r in regions):
                sensitive.update(_tokens(ws.title))
            # Inspect all cells, including omitted and hidden ones, for collision checks.
            for row in ws.iter_rows():
                for c in row:
                    if _decision_marker(c.value) or (c.comment and _decision_marker(c.comment.text)):notices.add("decision_block")
                    if (c.row,c.column) not in approved_header_positions:
                        sensitive.update(_tokens(c.value))
                        if type(c.value) in (int,float) and 0<=c.value<10**15 and int(c.value)==c.value:
                            numeric_source.add(int(c.value))
                    if c.data_type=="f":notices.add("formulas")
                    if c.comment:
                        notices.add("comments")
                        sensitive.update(_tokens(c.comment.text))
                        sensitive.update(_tokens(c.comment.author))
                    if c.hyperlink:
                        notices.add("external")
                        sensitive.update(_tokens(c.hyperlink.target))
                    if not _plain_format(c.number_format):
                        sensitive.update(_tokens(c.number_format))
        if set(header_depths)-{r.sheet for r in regions}:
            raise ForgeError("Unknown header selection")
        if selections is not None and set(selections)!=seen:
            raise ForgeError("Selection references missing or hidden sheet")
        if not regions:
            raise ForgeError("No visible supported region")
        for cleared,body_text in pending_overlaps:
            for label in cleared:
                heading_overlaps.update(x for x in sensitive if (x==label or 6<=len(x)<=128 and x in label) and x not in body_text)
        if getattr(wb.properties,"creator",None) in (NAME,"Sheet Forge") and "own_output" not in remarks:remarks.append("own_output")
        return Project(tuple(regions),sensitive,headings,numeric_source,frozenset(notices),heading_overlaps,tuple(remarks),
                       _decision_places(wb) if "decision_block" in notices else ())
    except ForgeError:
        raise
    except Exception:
        raise ForgeError("Unable to inspect selected workbook") from None

def _auto_selection(wb):
    selections,depths,remarks={},{},[]
    for idx,ws in enumerate(wb.worksheets[:MAX_SHEETS+1],1):
        if ws.sheet_state!="visible":continue
        if ws.max_row>MAX_ROWS or ws.max_column>MAX_COLS:raise ForgeError("Grid limit")
        tables,found=find_tables(ws)
        if not tables:continue
        selections[idx]=[f"{get_column_letter(a)}{b}:{get_column_letter(c)}{d}" for (a,b,c,d),_ in tables]
        depths[idx]=[depth for _,depth in tables]
        remarks.extend(x for x in found if x not in remarks)
    if not selections:raise ForgeError("No visible supported region")
    return selections,depths,remarks

def build(project: Project, rows: int | None, rules: dict[tuple[int,int],Rule] | None = None,
          approved_sheets: set[int] | None = None, *, preserve_coordinates: bool = False,
          region_rows: dict[int,int] | None = None, preserve_palette: bool = False,
          push_down: bool = False) -> tuple[bytes,dict]:
    """Fresh workbook, explicit approvals only. No source data values copied.
    ``push_down`` keeps columns and moves a lower table down instead of refusing an overlap.
    """
    if "decision_block" in project.notices:raise ForgeError("Admissions decision workbook blocked")
    if rows is not None and (type(rows) is not int or not 0<=rows<=1000):
        raise ForgeError("Synthetic row limit")
    region_rows=region_rows or {}
    if not set(region_rows)<={r.key for r in project.regions} or any(type(n) is not int or not 0<=n<=1000 for n in region_rows.values()):raise ForgeError("Invalid region row count")
    counts={r.key:region_rows.get(r.key,r.visible_rows if rows is None else rows) for r in project.regions}
    if any(not 0<=n<=1000 for n in counts.values()): raise ForgeError("Synthetic row limit")
    rules, approved_sheets = rules or {}, approved_sheets or set()
    keys = {(r.key,f.column) for r in project.regions for f in r.fields}
    if not set(rules)<=keys or not approved_sheets<={r.sheet for r in project.regions}:
        raise ForgeError("Unknown rule or sheet")
    positions={}
    layouts={}
    dimensions={}
    next_row={}
    for r in project.regions:
        first=r.top if preserve_coordinates else next_row.get(r.sheet,1)
        last=first+r.header_depth-1+counts[r.key]
        left=r.left if preserve_coordinates else 1
        right=r.right if preserve_coordinates else len(r.fields)
        box=(left,first,right,last)
        if push_down and preserve_coordinates:
            for prior in sorted(layouts.get(r.sheet,[]),key=lambda x:x[1]):
                if _overlap((left,first-1,right,last),prior):
                    first,last=prior[3]+2,prior[3]+2+last-first
                    box=(left,first,right,last)
        if last>MAX_ROWS or any(_overlap(box,prior) for prior in layouts.get(r.sheet,[])):
            raise ForgeError("Generated regions overlap or exceed bounds; reduce rows or stack regions",code="overlap",where=(r.key,r.left))
        positions[r.key]=first
        layouts.setdefault(r.sheet,[]).append(box)
        next_row[r.sheet]=last+2
        old=dimensions.get(r.sheet,(0,0))
        dimensions[r.sheet]=(max(old[0],right),max(old[1],last))
    if sum(c*n for c,n in dimensions.values())>MAX_CELLS:
        raise ForgeError("Output cell limit")
    allowed = KINDS|EXTRA_KINDS|{"blank","remove","retain","formula"}
    parsed_rules={}
    groups={}
    for r in project.regions:
        for f in r.fields:
            rule=rules.get((r.key,f.column),Rule(f.kind,f.pattern))
            try: parsed_rules[(r.key,f.column)]=parameters(rule.kind,rule.parameters)
            except (ValueError,TypeError,OverflowError):raise ForgeError("Invalid generator settings") from None
            if rule.kind=="sum":
                for operand in parsed_rules[(r.key,f.column)]:
                    other=next((x for x in r.fields if x.column==operand),None)
                    if operand==f.column or other is None or rules.get((r.key,operand),Rule(other.kind,other.pattern)).kind not in {"number","derived"}:
                        raise ForgeError("Sum requires numeric generated columns in the same table")
            if rule.kind=="derived":
                for operand in parsed_rules[(r.key,f.column)][1:]:
                    other=next((x for x in r.fields if x.column==operand),None)
                    if operand==f.column or other is None or rules.get((r.key,operand),Rule(other.kind,other.pattern)).kind not in {"number","derived"}:
                        raise ForgeError("Computed column requires numeric generated columns in the same table")
            if rule.kind=="retain" and (not rule.approved_retention or not f.retention_safe or counts[r.key]!=r.visible_rows or len(f.retained_values)!=counts[r.key] or rule.blank_every or rule.link):
                raise ForgeError("Retention requires explicit approval, safe literal values and matching original row count")
            if rule.approved_retention and rule.kind!="retain":raise ForgeError("Unexpected retention approval")
            if rule.kind=="formula" and (not rule.approved_formula or f.formula_template is None or rule.link or rule.blank_every):raise ForgeError("Formula retention requires approved uniform numeric formula")
            if rule.approved_formula and rule.kind!="formula":raise ForgeError("Unexpected formula approval")
            if type(rule.offset) is not int or not 0<=rule.offset<=8000:raise ForgeError("Invalid generation rule")
            if rule.link_role not in {"row","primary","foreign"} or (rule.link_role!="row" and (rule.kind!="id" or not rule.link)) or type(rule.blank_every) is not int or not 0<=rule.blank_every<=1000 or (rule.link and rule.blank_every):
                raise ForgeError("Invalid relationship or missingness rule")
            if rule.link:
                groups.setdefault(rule.link,[]).append((rule.link_role,counts[r.key]))
    parent_counts={}
    for key,members in groups.items():
        roles={role for role,_ in members}
        if roles=={"row"}: continue
        parents=[count for role,count in members if role=="primary"]
        if "row" in roles or len(parents)!=1 or ("foreign" in roles and parents[0]==0):
            raise ForgeError("Each relational group requires one nonempty primary")
        parent_counts[key]=parents[0]
    # Select one independent non-colliding ID sequence per linked group/field.
    specs={}
    own_numbers={}
    id_fields={}
    plain_numbers=set()
    for r in project.regions:
        for f in r.fields:
            rule=rules.get((r.key,f.column),Rule(f.kind,f.pattern))
            if rule.kind!="id": continue
            pat=rule.pattern or "UUUU-DDDDDD"
            storage=f.numeric_id and set(pat)=={"D"}
            key=("group",rule.link) if rule.link else ("field",r.key,f.column)
            count=parent_counts[rule.link] if rule.link_role=="foreign" else counts[r.key]
            prev=specs.get(key)
            if prev and prev[:2]!=(pat,storage):raise ForgeError("Inconsistent linked ID pattern or storage type")
            specs[key]=(pat,storage,max(count,prev[2] if prev else 0))
            # Numbers shown without leading zeros start where they have as many digits as the pattern.
            if storage and not re.fullmatch(r"0{2,12}",f.fmt):plain_numbers.add(key)
            own_numbers[key]=own_numbers.get(key,frozenset())|f.own_numbers
            id_fields.setdefault(key,(r.key,f.column))
    offsets={}
    # The same test as the final check: an ID may also contain a shorter ID from another column.
    audit=TextAudit(project.sensitive | project.headings)
    for key,(pat,storage,count) in specs.items():
        if not count: offsets[key]=0;continue
        # Bound work; prefer the first contiguous sequence not containing observed IDs.
        # Short numeric IDs share their range with scores and years. If avoiding every number in the
        # workbook is impossible, still never emit a number from the ID column itself.
        starts=(10**(len(pat)-1)+1,1) if key in plain_numbers and len(pat)>1 else (1,)
        for numbers,start in ((x,y) for x in ((project.numeric_source,own_numbers[key]) if storage else (set(),)) for y in starts):
            run=0
            for n in range(start,start+10000+count):
                try: value=pattern_value(pat,n)
                except ForgeError:break
                forbidden=int(value) in numbers if storage else audit.matches(_normal(value))
                run=0 if forbidden else run+1
                if run>=count:
                    offsets[key]=n-count
                    break
            if key in offsets:break
        if key not in offsets:raise ForgeError("ID capacity or source collision: choose a longer pattern",code="id_capacity",where=id_fields[key])
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = NAME
    approved_cells={}
    approved_titles={}
    origins={}
    links = {}
    expected = {}
    output_schema=[]
    sheets={}
    region_schema=[]
    retained_cells={}
    expected_formulas={}
    retained_columns=0
    try:
        for i,r in enumerate(project.regions,1):
            if r.sheet not in sheets:
                title=r.label if r.sheet in approved_sheets else f"Sheet_{len(sheets)+1:02d}"
                if r.sheet in approved_sheets: approved_titles[title]=_normal(title)
                if title.casefold() in {s.casefold() for s in wb.sheetnames}:
                    raise ForgeError("Duplicate output sheet title")
                sheets[r.sheet]=wb.create_sheet(title)
            ws=sheets[r.sheet]
            title=ws.title
            outcol=0
            header_start=positions[r.key]
            header_row = header_start+r.header_depth-1
            for offset in range(r.header_depth):
                row=header_start+offset
                h=r.header_heights[offset] if offset<len(r.header_heights) else 15
                ws.row_dimensions[row].height=max(ws.row_dimensions[row].height or 0,h)
            for row in range(header_row+1,header_row+counts[r.key]+1):
                ws.row_dimensions[row].height=max(ws.row_dimensions[row].height or 0,r.data_height)
            kept = 0
            repeats=column_groups([(f.column,rules.get((r.key,f.column),Rule(f.kind,f.pattern)),f.label) for f in r.fields])
            mapping={}
            waiting={}
            labels={}
            output_fields=[]
            for f in r.fields:
                rule=rules.get((r.key,f.column),Rule(f.kind,f.pattern))
                if rule.kind!="remove": mapping[f.column]=f.column if preserve_coordinates else len(mapping)+1
            preserved_merges=[]
            for a,b,c,d in r.merges:
                if all(j in mapping for j in range(a,c+1)):
                    preserved_merges.append((mapping[a],header_start+b-r.top,mapping[c],header_start+d-r.top))
            for f in r.fields:
                rule = rules.get((r.key,f.column),Rule(f.kind,f.pattern))
                if rule.kind not in allowed or (rule.pattern and rule.kind!="id") or (rule.link and rule.kind!="id") or type(rule.category_count) is not int or not 0<=rule.category_count<=32 or (rule.category_count and rule.kind!="category"):
                    raise ForgeError("Invalid generation rule")
                if rule.kind=="remove":
                    continue
                if rule.link:
                    # Links are synthetic row ordinal groups, not copied original associations.
                    pat = rule.pattern or "UUUU-DDDDDD"
                    spec=(pat,f.numeric_id and set(pat)=={"D"})
                    if rule.link in links and links[rule.link]!=spec:
                        raise ForgeError("Inconsistent linked ID pattern or storage type")
                    links[rule.link]=spec
                kept += 1
                outcol = f.column if preserve_coordinates else outcol+1
                label = f.label if rule.approved_label and f.label else f"Field_{outcol:03d}"
                if len(label)>MAX_LABEL: raise ForgeError("Approved label exceeds safe length",code="label_length",where=(r.key,f.column))
                label_row=header_row
                for a,b,c,d in preserved_merges:
                    if a==c==outcol and d==header_row: label_row=b
                if rule.approved_label and f.label:
                    approved_cells[(title,label_row,outcol)]=_normal(label)
                labels[(label_row,outcol)]=label
                origins[(title,outcol,label_row,header_row+counts[r.key])]=(r.key,f.column)
                cell = _literal(ws,label_row,outcol,label)
                apply(cell,f.header_style,preserve_palette,header=True)
                dim=ws.column_dimensions[get_column_letter(outcol)]
                dim.width=max(dim.width if len(layouts[r.sheet])>1 else 0,f.width)
                if rule.kind=="retain":retained_columns+=1
                params=parsed_rules[(r.key,f.column)]
                fmt=output_format(rule.kind,f.fmt,params,f.numeric_id and set(rule.pattern or "UUUU-DDDDDD")=={"D"})
                output_fields.append({"column":outcol,"label":label,"header_row":label_row,"kind":rule.kind,"number_format":fmt,"generator_parameters":([str(x) for x in params] if rule.kind in {"date","datetime"} else [mapping[x] for x in params] if rule.kind=="sum" else [params[0],*(mapping[x] for x in params[1:])] if rule.kind=="derived" else list(params)),"id_pattern":(rule.pattern or "UUUU-DDDDDD") if rule.kind=="id" else None,"category_count":(rule.category_count or f.category_count) if rule.kind=="category" else None,"link_role":rule.link_role,"link_group":list(groups).index(rule.link)+1 if rule.link else None,"blank_every":rule.blank_every})
                output_fields[-1].update({"width":f.width,"numeric_id":bool(rule.kind=="id" and f.numeric_id and set(rule.pattern or "UUUU-DDDDDD")=={"D"}),"header_style":asdict(capture(cell,True)),"data_style":asdict(f.data_style if preserve_palette else replace(f.data_style,foreground="000000",background=None))})
                if rule.kind=="derived":waiting[f.column]=(outcol,params,fmt,rule.blank_every)
                styled=None
                def finish(cell):
                    nonlocal styled
                    if styled is None:
                        cell.number_format=fmt
                        apply(cell,f.data_style,preserve_palette)
                        styled=cell
                    else:apply_like(cell,styled)
                for n in range(1,counts[r.key]+1):
                    ordinal_n=n+rule.offset
                    if rule.kind in {"blank","derived"} or (rule.blank_every and n%rule.blank_every==0):
                        finish(ws.cell(header_row+n,outcol))
                        continue
                    pat=rule.pattern or "UUUU-DDDDDD"
                    if rule.kind=="id":
                        ordinal=(n-1)%parent_counts[rule.link]+1 if rule.link_role=="foreign" else n
                        key=("group",rule.link) if rule.link else ("field",r.key,f.column)
                        v=pattern_value(pat,ordinal+offsets[key])
                        if f.numeric_id and set(pat)=={"D"}: v=int(v)
                    elif rule.kind=="category":
                        v=f"Group-{(n-1)%(rule.category_count or f.category_count)+1}"
                    elif rule.kind=="retain":
                        v=f.retained_values[n-1]
                        retained_cells[(title,header_row+n,outcol)]=v
                    elif rule.kind=="formula":
                        row=header_row+n
                        source_row,expr=f.formula_template
                        numeric={x.column for x in r.fields if rules.get((r.key,x.column),Rule(x.kind,x.pattern)).kind in {"number","derived"}}
                        try:value=translate(expr,source_row,row,mapping,lambda c:c in numeric and c!=f.column)
                        except (ValueError,TypeError,OverflowError):raise ForgeError("Formula requires same-row generated numeric operands") from None
                        finish(ws.cell(row,outcol,value))
                        expected_formulas[(title,row,outcol)]=value
                        continue
                    elif rule.kind=="sum":
                        row=header_row+n
                        value="=SUM("+",".join(get_column_letter(mapping[col])+str(row) for col in params)+")"
                        finish(ws.cell(row,outcol,value))
                        expected_formulas[(title,row,outcol)]=value
                        continue
                    elif rule.kind in {"postal","time","datetime","date","name","kana","address","serial"} or (rule.kind=="number" and params):v=varied(rule.kind,ordinal_n if rule.kind in {"name","kana","address","postal"} else n,params,outcol-1,repeats.get(f.column,0))
                    elif rule.kind=="number" and f.fmt.endswith("%"):v=((n*7+(outcol-1)*37)%101)/100
                    elif rule.kind=="number" and f.fmt in {"0.0","0.00","0.000","#,##0.00"}:v=((n*7+(outcol-1)*37)%101)+0.25
                    elif rule.kind=="number":v=(n*7+(outcol-1)*37)%101  # columns differ from each other
                    else: v=_value(rule.kind,ordinal_n if rule.kind in {"email","phone","text"} else n,repeats.get(f.column,0))
                    cell = _literal(ws,header_row+n,outcol,v)
                    if rule.kind=="retain":
                        # Retain the safe date/time storage type, not a custom source format.
                        if not (isinstance(v,(date,datetime,time,timedelta)) and fmt=="General"):cell.number_format = fmt
                        apply(cell,f.data_style,preserve_palette)
                    else:finish(cell)
                if rule.kind=="category" and counts[r.key]:
                    formula='"'+",".join(f"Group-{i}" for i in range(1,(rule.category_count or f.category_count)+1))+'"'
                    if len(formula)<=255:
                        dv=DataValidation(type="list",formula1=formula,allow_blank=True,showErrorMessage=True)
                        ws.add_data_validation(dv)
                        dv.add(f"{get_column_letter(outcol)}{header_row+1}:{get_column_letter(outcol)}{header_row+counts[r.key]}")
                        output_fields[-1]["dropdown"]=True
                    else: output_fields[-1]["dropdown"]=False
            # Totals come last, each after the columns it is computed from.
            while waiting:
                ready=[c for c,(_,params,*_) in waiting.items() if not set(params[1:])&set(waiting)]
                if not ready:raise ForgeError("Computed columns depend on each other")
                for column in ready:
                    place,params,fmt,blank=waiting.pop(column)
                    places=None if fmt=="General" else len(fmt.partition(".")[2])
                    for n in range(1,counts[r.key]+1):
                        if not (blank and n%blank==0):
                            ws.cell(header_row+n,place).value=compute(params[0],[ws.cell(header_row+n,mapping[c]).value for c in params[1:]],places)
            if not kept:
                raise ForgeError("All columns removed")
            # Upper headings are newly generated, never copied. Recreate safe merges.
            for rr in range(header_start,header_row):
                for cc in mapping.values():
                    if (rr,cc) in labels: continue
                    covered=next(((a,b,c,d) for a,b,c,d in preserved_merges if a<=cc<=c and b<=rr<=d),None)
                    if covered and (rr,cc)!=(covered[1],covered[0]): continue
                    cell=_literal(ws,rr,cc,f"GroupHeader_{rr-header_start+1}_{cc:03d}")
                    cell.font=Font(bold=True,color="FFFFFF")
                    cell.fill=PatternFill("solid",fgColor="555555")
                    cell.alignment=Alignment(horizontal="center")
            for a,b,c,d in preserved_merges:
                ws.merge_cells(start_row=b,start_column=a,end_row=d,end_column=c)
            if len(layouts[r.sheet])==1:ws.freeze_panes=f"A{header_row+1}"
            expected[title]=max(expected.get(title,0),outcol)
            region_schema.append({"sheet_name":title,"region":i,"header_start":header_start,"header_depth":r.header_depth,"rows":counts[r.key],"merges":preserved_merges,"fields":output_fields,"header_heights":[r.header_heights[j] if j<len(r.header_heights) else 15 for j in range(r.header_depth)],"data_height":r.data_height})
        out = io.BytesIO()
        wb.save(out)
        raw = out.getvalue()
    finally:
        wb.close()
    _check_zip(raw,output=True)
    check = load_workbook(io.BytesIO(raw),data_only=False,keep_links=False)
    try:
        if [(s.title,s.max_column) for s in check.worksheets]!=list(expected.items()):
            raise ForgeError("Output structure mismatch")
        # Exact short-text and bounded whole-source substring checks, not anonymization proof.
        source_audit=TextAudit(project.sensitive-project.heading_overlaps)
        def origin(title,row,col):
            return next((key for (t,c,top,bottom),key in origins.items() if t==title and c==col and top<=row<=bottom),None)
        for ws in check.worksheets:
            if not _placeholder(ws.title) and (source_audit if approved_titles.get(ws.title)==_normal(ws.title) else audit).matches(_normal(ws.title)):
                raise ForgeError("Source text collision; candidate blocked",code="title_collision",where=(next(k for k,s in sheets.items() if s.title==ws.title),0))
            for row in ws.iter_rows():
                for c in row:
                    key=(ws.title,c.row,c.column)
                    if key in expected_formulas:
                        if c.data_type!="f" or c.value!=expected_formulas[key]:raise ForgeError("Generated formula mismatch")
                        continue
                    if c.data_type=="f":raise ForgeError("Unexpected output formula")
                    if key in retained_cells:
                        expected_value=retained_cells[key]
                        # Date-only values can reopen as midnight datetime; do not coerce other types.
                        if type(expected_value) is date and type(c.value) is datetime:
                            if c.value.time()!=time() or c.value.date()!=expected_value:raise ForgeError("Retained cell mismatch")
                        elif c.value!=expected_value or (type(expected_value) is bool and type(c.value) is not bool):
                            raise ForgeError("Retained cell mismatch")
                        continue
                    if isinstance(c.value,str):
                        normalized=_normal(c.value)
                        approved=approved_cells.get(key)==normalized
                        if not approved and _placeholder(c.value):continue
                        checker=source_audit if approved else audit
                        if checker.matches(normalized):raise ForgeError("Source text collision; candidate blocked",code="label_collision" if approved else "value_collision",where=origin(*key))
        for ws in check.worksheets:
            if any(c.comment or c.hyperlink for row in ws.iter_rows() for c in row):
                raise ForgeError("Unexpected output content")
    finally:
        check.close()
    for title in expected:
        regs=[r for r in region_schema if r["sheet_name"]==title]
        output_schema.append({**regs[0],"regions":regs} if len(regs)==1 else {"sheet_name":title,"regions":regs,"fields":[f for r in regs for f in r["fields"]]})
    return raw,{"status":"review_required","sheets":len(expected),"regions":len(region_schema),"requested_rows":rows,"generated_rows":list(counts.values()),"preserve_coordinates":preserve_coordinates,"approximate_palette":preserve_palette,
                "output_schema":{"schema_version":2,"status":"review_required","sheets":output_schema},
                "retained_columns":retained_columns,"retained_cells":len(retained_cells),"generated_formulas":len(expected_formulas),
                "checks":["fresh_workbook","zip_allowlist","relationship_and_content_type_audit","reopened","normalized_exact_and_bounded_substring_collision"],
                "limitations":["not anonymous by guarantee","numeric non-ID values, arbitrary fragments and indirect identifiers not comprehensively audited",
                               "user review mandatory; explicitly retained cells or formulas contain original information","synthetic fixtures only"]}
