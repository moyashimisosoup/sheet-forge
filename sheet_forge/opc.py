"""Bounded OOXML relationship and content-type audit. No source values logged."""
import posixpath
import re
from defusedxml.ElementTree import fromstring

S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
OFFICE = R[1:-1] + "/"
PKG = REL[1:-1] + "/"
TYPE = "application/vnd.openxmlformats-officedocument."
SHEET = re.compile(r"xl/worksheets/sheet[0-9]+\.xml\Z")
WORKBOOK_TYPE = TYPE+"spreadsheetml.sheet.main+xml"
SHEET_TYPE = TYPE+"spreadsheetml.worksheet+xml"
KNOWN = {
    "xl/workbook.xml":WORKBOOK_TYPE,
    "xl/styles.xml":TYPE+"spreadsheetml.styles+xml",
    "xl/theme/theme1.xml":TYPE+"theme+xml",
    "docProps/core.xml":"application/vnd.openxmlformats-package.core-properties+xml",
    "docProps/app.xml":TYPE+"extended-properties+xml",
}
ROOT_REL = {OFFICE+"officeDocument":"xl/workbook.xml",
            PKG+"metadata/core-properties":"docProps/core.xml",
            OFFICE+"extended-properties":"docProps/app.xml"}
BOOK_REL = {OFFICE+"styles":"xl/styles.xml",OFFICE+"theme":"xl/theme/theme1.xml"}
SHEET_TAGS = set(("worksheet sheetPr outlinePr pageSetUpPr dimension sheetViews sheetView pane selection "
                  "sheetFormatPr cols col sheetData row c is t v mergeCells mergeCell pageMargins "
                  "dataValidations dataValidation formula1 f").split())

def _root(z,path):
    return fromstring(z.read(path),forbid_dtd=True,forbid_entities=True,forbid_external=True)

def _target(base,value):
    if not isinstance(value,str) or not value or "\\" in value or ":" in value or "%" in value or "?" in value or "#" in value:
        raise ValueError("Unsupported package target")
    p=posixpath.normpath(value.lstrip("/") if value.startswith("/") else posixpath.join(base,value))
    if p in (".","..") or p.startswith("../"): raise ValueError("Package target escapes root")
    return p

def _rels(z,path,base,names):
    root=_root(z,path)
    if root.tag!=REL+"Relationships":raise ValueError("Invalid relationship root")
    result={}
    for e in root:
        if e.tag!=REL+"Relationship":raise ValueError("Invalid relationship")
        rid,kind=e.get("Id"),e.get("Type")
        if not rid or not kind or rid in result:raise ValueError("Duplicate relationship")
        mode=e.get("TargetMode","Internal")
        if mode=="External":
            result[rid]=(kind,None)
        elif mode=="Internal":
            target=_target(base,e.get("Target"))
            if target not in names:raise ValueError("Missing package target")
            result[rid]=(kind,target)
        else:raise ValueError("Unknown relationship mode")
    return result

def _check_formulas(sheet):
    cells={}
    for c in sheet.iter(S+"c"):
        addr=c.get("r","")
        if addr in cells:raise ValueError("Duplicate cell")
        cells[addr]=c
    checked=0
    for addr,c in cells.items():
        f=c.find(S+"f")
        if f is None:continue
        checked+=1
        row=re.fullmatch(r"[A-Z]{1,3}([1-9][0-9]{0,4})",addr)
        value=f.text or ""
        m=re.fullmatch(r"SUM\(([A-Z]{1,3}[1-9][0-9]{0,4}(?:,[A-Z]{1,3}[1-9][0-9]{0,4}){0,7})\)",value)
        cache=c.find(S+"v")
        if not row or not m or f.attrib or len(c.findall(S+"f"))!=1 or c.get("t","n")!="n" or (cache is not None and cache.text not in (None,"")):
            raise ValueError("Unexpected formula")
        args=m.group(1).split(",")
        if len(set(args))!=len(args):raise ValueError("Duplicate formula operand")
        for ref in args:
            target=cells.get(ref)
            match=re.fullmatch(r"[A-Z]{1,3}([1-9][0-9]{0,4})",ref)
            if ref==addr or match.group(1)!=row.group(1) or target is None or target.find(S+"f") is not None or target.get("t","n")!="n":
                raise ValueError("Unsafe formula operand")
            v=target.find(S+"v")
            if v is not None and v.text and not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?",v.text):
                raise ValueError("Non-numeric formula operand")
    if checked!=sum(1 for _ in sheet.iter(S+"f")):raise ValueError("Unexpected formula position")

def check_package(z,names,output=False):
    """Accept the normal XLSX workbook/sheet graph. Reject alternate sheet paths."""
    ct=_root(z,"[Content_Types].xml")
    if ct.tag!=CT+"Types":raise ValueError("Invalid content types")
    overrides={};defaults={}
    for e in ct:
        if e.tag==CT+"Override":
            path=e.get("PartName","")
            if not path.startswith("/") or path[1:] not in names or path[1:] in overrides:
                raise ValueError("Invalid content override")
            kind=e.get("ContentType","")
            overrides[path[1:]]=kind
            if kind==SHEET_TYPE and not SHEET.fullmatch(path[1:]):
                raise ValueError("Alternate worksheet path")
            if kind==TYPE+"spreadsheetml.sharedStrings+xml" and path!="/xl/sharedStrings.xml":
                raise ValueError("Alternate shared strings path")
            if kind==TYPE+"spreadsheetml.styles+xml" and path!="/xl/styles.xml":
                raise ValueError("Alternate styles path")
        elif e.tag==CT+"Default":
            ext=e.get("Extension","")
            if not ext or ext in defaults:raise ValueError("Invalid content default")
            defaults[ext]=e.get("ContentType")
        else:raise ValueError("Unexpected content type")
    if overrides.get("xl/workbook.xml")!=WORKBOOK_TYPE:
        raise ValueError("Only ordinary xlsx workbook supported")
    top=_rels(z,"_rels/.rels","",names)
    if [p for k,p in top.values() if k==OFFICE+"officeDocument"]!=["xl/workbook.xml"]:
        raise ValueError("Invalid workbook relationship")
    book=_root(z,"xl/workbook.xml")
    if book.tag!=S+"workbook":raise ValueError("Invalid workbook root")
    rels=_rels(z,"xl/_rels/workbook.xml.rels","xl",names)
    sheets=book.find(S+"sheets")
    if sheets is None or not 1<=len(sheets)<=20:raise ValueError("Sheet limit")
    seen=set()
    for sh in sheets:
        rid=sh.get(R+"id")
        typ,target=rels.get(rid,(None,None))
        if sh.tag!=S+"sheet" or typ!=OFFICE+"worksheet" or not target or not SHEET.fullmatch(target) or target in seen or overrides.get(target)!=SHEET_TYPE:
            raise ValueError("Invalid worksheet relationship")
        if _root(z,target).tag!=S+"worksheet":raise ValueError("Invalid worksheet root")
        seen.add(target)
    if output:
        if seen!={n for n in names if SHEET.fullmatch(n)}:raise ValueError("Unreferenced worksheet")
        if defaults!={"rels":"application/vnd.openxmlformats-package.relationships+xml","xml":"application/xml"}:
            raise ValueError("Unexpected output default")
        if overrides!={**{p:k for p,k in KNOWN.items() if p in names},**{p:SHEET_TYPE for p in seen}}:
            raise ValueError("Unexpected output content type")
        if dict(top.values())!=ROOT_REL or len(top)!=len(ROOT_REL):raise ValueError("Unexpected root relations")
        if len(rels)!=len(seen)+len(BOOK_REL):raise ValueError("Unexpected workbook relations")
        if {k:p for k,p in rels.values() if k!=OFFICE+"worksheet"}!=BOOK_REL or {p for k,p in rels.values() if k==OFFICE+"worksheet"}!=seen:
            raise ValueError("Unexpected workbook relation")
        for e in book.iter():
            if e.tag==S+"definedName" or e.tag==S+"externalReference":
                raise ValueError("Unexpected workbook feature")
        for path in seen:
            sheet=_root(z,path)
            _check_formulas(sheet)
            for e in sheet.iter():
                if not e.tag.startswith(S) or e.tag[len(S):] not in SHEET_TAGS:raise ValueError("Unexpected worksheet feature")
                if e.tag==S+"dataValidation":
                    # Only generated, literal Group-N lists. No references or external formulas.
                    v=e.find(S+"formula1")
                    text=v.text if v is not None else ""
                    if e.get("type")!="list" or not text or len(text)>255 or not re.fullmatch(r'"Group-1(?:,Group-[0-9]{1,2})*"',text):
                        raise ValueError("Unexpected validation rule")
                    expected='"'+",".join("Group-"+str(i) for i in range(1,len(text[1:-1].split(","))+1))+'"'
                    if text!=expected:raise ValueError("Unexpected validation choices")
                if e.tag==S+"formula1":
                    # Parent validation is checked above; any other position is invalid.
                    if not any(e is child for dv in sheet.iter(S+"dataValidation") for child in dv):
                        raise ValueError("Unexpected formula")
