"""Import a bounded, untrusted Sheet Forge output schema. No source workbook."""
from dataclasses import dataclass
from decimal import Decimal
import json
import re
from pathlib import Path
from openpyxl.utils import get_column_letter
from .core import ForgeError, MAX_ROWS, MAX_COLS, MAX_CELLS, MAX_SHEETS, MAX_LABEL, SAFE_FORMATS, KINDS
from .studio import Project, Region, Field, Rule, PATTERN, _heading_notices, _tokens, _overlap
from .generators import DERIVED, EXTRA_KINDS, parameters
from .styles import SafeStyle, PALETTE, BORDERS

MAX_JSON=4*1024*1024
REGION={"sheet_name","region","header_start","header_depth","rows","merges","fields"}
REGION_EXTRA={"header_heights","data_height"}
FIELDS={"column","label","header_row","kind","number_format","generator_parameters","id_pattern","category_count","link_role","link_group","blank_every"}
FIELD_EXTRA={"dropdown","width","numeric_id","header_style","data_style"}
STYLE={"bold","italic","size","horizontal","vertical","wrap","foreground","background","borders"}

def require(condition):
    if not condition:raise ForgeError("Invalid or unsupported structure JSON")

def integer(x,lo,hi):
    require(type(x) is int and lo<=x<=hi)
    return x

def keys(obj,required,optional=()):
    require(isinstance(obj,dict) and required<=obj.keys() and obj.keys()<=required|set(optional))

def literal(x,maxlen,breaks=False):
    # Headings may contain line breaks (Alt+Enter); sheet names may not.
    require(isinstance(x,str) and 1<=len(x)<=maxlen and not any((ord(c)<32 and not (breaks and c in "\n\t")) or 0xD800<=ord(c)<=0xDFFF or ord(c) in (0xFFFE,0xFFFF) for c in x))
    return x

def unique_object(pairs):
    result={}
    for k,v in pairs:
        require(k not in result)
        result[k]=v
    return result

def style(value,header=False):
    if value is None:return SafeStyle(bold=header)
    keys(value,STYLE)
    require(all(type(value[k]) is bool for k in ("bold","italic","wrap")))
    integer(value["size"],8,24)
    require(value["horizontal"] in ("general","left","center","right","justify","distributed","fill"))
    require(value["vertical"] in ("top","center","bottom","justify","distributed"))
    require(value["foreground"] in PALETTE and (value["background"] is None or value["background"] in PALETTE))
    b=value["borders"]
    require(isinstance(b,list) and len(b)==4 and all(isinstance(x,str) and (not x or x in BORDERS) for x in b))
    return SafeStyle(**{**value,"borders":tuple(b)})

def generator(kind,p):
    require(isinstance(p,list) and len(p)<=(25 if kind=="derived" else 8))
    if not p:
        require(kind not in ("sum","derived"))
        return ""
    if kind=="number":
        require(len(p)==3)
        places=integer(p[2],0,4)
        lo=integer(p[0],-9999999999999,9999999999999)
        hi=integer(p[1],lo,9999999999999)
        raw=",".join((format(Decimal(lo).scaleb(-places),"f"),format(Decimal(hi).scaleb(-places),"f"),str(places)))
    elif kind in ("date","datetime"):
        require((len(p)==2 or kind=="datetime" and len(p)==4) and all(isinstance(x,str) and len(x)==(10 if i<2 else 5) for i,x in enumerate(p)))
        raw=",".join(p)
    elif kind=="time":
        require(len(p)==2 and all(isinstance(x,str) and len(x)==5 for x in p))
        raw=",".join(p)
    elif kind in ("name","kana"):
        require(p in (["family"],["given"]))
        raw=p[0]
    elif kind=="address":
        require(len(p)==1 and isinstance(p[0],str))
        raw=p[0]
    elif kind=="derived":
        require(isinstance(p[0],str) and p[0] in DERIVED)
        raw=",".join([p[0],*(get_column_letter(integer(x,1,MAX_COLS)) for x in p[1:])])
    elif kind=="sum":
        raw=",".join(get_column_letter(integer(x,1,MAX_COLS)) for x in p)
    else:raise ForgeError("Unexpected generator parameters")
    parameters(kind,raw)
    return raw

@dataclass
class Imported:
    project: Project
    rules: dict
    sheets: set
    substitutions: int
    styles: bool

def decode(data):
    """Validate only metadata emitted by Sheet Forge v2. Unknown keys fail closed."""
    try:return _decode(data)
    except ForgeError:raise
    except (TypeError,ValueError,KeyError,OverflowError,AttributeError,RecursionError):
        raise ForgeError("Invalid or unsupported structure JSON") from None

def _decode(data):
    keys(data,{"schema_version","status","sheets"})
    require(type(data["schema_version"]) is int and data["schema_version"]==2 and data["status"]=="review_required")
    sheets=data["sheets"];require(isinstance(sheets,list) and 1<=len(sheets)<=MAX_SHEETS)
    regions=[];rules={};titles=set();ids=set();notices=set();headings=set();substitutions=0;has_styles=False;area=0
    for sheet_no,s in enumerate(sheets,1):
        keys(s,{"sheet_name","regions","fields"},REGION|REGION_EXTRA)
        title=literal(s["sheet_name"],31)
        require(not re.search(r"[\[\]:*?/\\]",title) and not title.startswith("'") and not title.endswith("'") and title.casefold() not in titles)
        titles.add(title.casefold());_heading_notices(title,notices);headings.update(_tokens(title))
        rs=s["regions"];require(isinstance(rs,list) and 1<=len(rs)<=8)
        # Redundant compatibility summaries may not disagree with canonical regions.
        for r in rs:keys(r,REGION,REGION_EXTRA)
        require(s["fields"]==[x for r in rs for x in r["fields"]])
        if len(rs)==1:
            require(all(s.get(k)==v for k,v in rs[0].items()))
        else:require(set(s)=={"sheet_name","regions","fields"})
        boxes=[]
        for r in rs:
            require(r["sheet_name"]==title and len(regions)<64)
            rid=integer(r["region"],1,64);require(rid not in ids);ids.add(rid)
            top=integer(r["header_start"],1,MAX_ROWS);depth=integer(r["header_depth"],1,5)
            rows=integer(r["rows"],0,1000);leaf=top+depth-1;bottom=leaf+rows;require(bottom<=MAX_ROWS)
            ff=r["fields"];require(isinstance(ff,list) and 1<=len(ff)<=MAX_COLS)
            for x in ff:keys(x,FIELDS,FIELD_EXTRA)
            columns=[integer(x["column"],1,MAX_COLS) for x in ff]
            require(columns==sorted(set(columns)))
            box=(columns[0],top,columns[-1],bottom)
            require(not any(_overlap(box,p) for p in boxes));boxes.append(box)
            merges=r["merges"];require(isinstance(merges,list) and len(merges)<=MAX_COLS*5)
            mm=[]
            for m in merges:
                require(isinstance(m,list) and len(m)==4)
                a,b,c,d=m
                require(all(type(x) is int for x in m) and columns[0]<=a<=c<=columns[-1] and top<=b<=d<=leaf and (a<c or b<d) and (d!=leaf or a==c))
                require(all(x in columns for x in range(a,c+1)) and not any(_overlap(m,p) for p in mm))
                mm.append(tuple(m))
            fields=[]
            for x,col in zip(ff,columns):
                label=literal(x["label"],MAX_LABEL,True);_heading_notices(label,notices);headings.update(_tokens(label))
                expected_header=next((b for a,b,c,d in mm if a==c==col and d==leaf),leaf)
                require(integer(x["header_row"],top,leaf)==expected_header)
                kind=x["kind"];require(isinstance(kind,str) and kind in KINDS|EXTRA_KINDS|{"blank","retain","formula"})
                fmt=x["number_format"];require(isinstance(fmt,str) and (fmt in SAFE_FORMATS or fmt=="yyyy-mm-dd hh:mm" or re.fullmatch(r"0{2,12}|0\.0000",fmt)))
                p=generator(kind,x["generator_parameters"])
                pat=x["id_pattern"];cat=x["category_count"];group=x["link_group"];role=x["link_role"]
                require(role in ("row","primary","foreign"))
                blank=integer(x["blank_every"],0,1000)
                if kind=="id":
                    require(isinstance(pat,str) and PATTERN.fullmatch(pat) and any(c in pat for c in "DUL"))
                    if group is not None:integer(group,1,MAX_COLS*64)
                    require((role=="row" or group is not None) and not(group is not None and blank))
                else:require(pat is None and group is None and role=="row")
                if kind=="category":integer(cat,1,32)
                else:require(cat is None)
                if "dropdown" in x:require(kind=="category" and type(x["dropdown"]) is bool)
                numeric=x.get("numeric_id",kind=="id" and fmt!="@")
                require(type(numeric) is bool and (not numeric or kind=="id" and set(pat)=={"D"}))
                # The original value or formula expression was deliberately never exported.
                if kind in ("retain","formula"):
                    kind="number" if kind=="formula" or fmt in {"0","0.0","0.00","0.000","0.0000","#,##0","#,##0.00","0%","0.0%","0.00%"} else "text"
                    substitutions+=1
                width=integer(x.get("width",15),8,40)
                hs=style(x.get("header_style"),True);ds=style(x.get("data_style"))
                has_styles=has_styles or "header_style" in x or "data_style" in x
                fields.append(Field(col,kind,fmt,pat or "",width,label,category_count=cat or 3,numeric_id=numeric,header_style=hs,data_style=ds,derived=p if kind=="derived" else ""))
                rules[(rid,col)]=Rule(kind,pat or "",True,f"group-{group}" if group is not None else "",cat or 0,role,blank,parameters=p)
            heights=r.get("header_heights",[15]*depth);require(isinstance(heights,list) and len(heights)==depth)
            heights=tuple(integer(x,12,72) for x in heights)
            dh=integer(r.get("data_height",15),12,72)
            regions.append(Region(sheet_no,columns[0],top,columns[-1],bottom,title,tuple(fields),depth,tuple(mm),rows,region_id=rid,header_heights=heights,data_height=dh))
        area+=max(b[2] for b in boxes)*max(b[3] for b in boxes)
        require(area<=MAX_CELLS)
    project=Project(tuple(regions),set(),headings,notices=frozenset(notices))
    return Imported(project,rules,set(range(1,len(sheets)+1)),substitutions,has_styles)

def load_schema(path: Path):
    try:
        require(path.suffix.lower()==".json")
        with path.open("rb") as f:raw=f.read(MAX_JSON+1)
        require(0<len(raw)<=MAX_JSON)
        data=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique_object,parse_constant=lambda _:require(False))
        return decode(data)
    except ForgeError:raise
    except (OSError,UnicodeError,ValueError,TypeError,RecursionError):
        raise ForgeError("Invalid or unsupported structure JSON") from None
