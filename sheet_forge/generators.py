"""Independent bounded generation presets; no source values or expressions."""
import re
from datetime import date,datetime,time,timedelta
from decimal import Decimal
from openpyxl.utils.cell import column_index_from_string

EXTRA_KINDS={"postal","time","datetime","sum","serial","derived"}
DERIVED={"sum":24,"average":24,"product":2,"difference":2}  # Most operands of each operation; at least two.
ADDRESS_PARTS=("prefecture","city","street","building")
NUM=re.compile(r"-?(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,4})?\Z",re.ASCII)
CLOCK=re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z",re.ASCII)
ISO=re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z",re.ASCII)
def parameters(kind, raw):
    if not isinstance(raw,str) or len(raw)>128:raise ValueError("Invalid generator settings")
    if not raw.strip():
        if kind in {"sum","derived"}:raise ValueError("Choose numeric operands")
        return ()
    a=[v.strip() for v in raw.split(",")]
    if kind=="number" and len(a)==3 and all(NUM.fullmatch(x) for x in a[:2]) and re.fullmatch("[0-4]",a[2]):
        lo,hi=map(Decimal,a[:2]); places=int(a[2]); scale=10**places
        if lo>hi or lo*scale!=int(lo*scale) or hi*scale!=int(hi*scale):
            raise ValueError("Invalid numeric interval")
        return int(lo*scale),int(hi*scale),places
    if kind in {"date","datetime"} and len(a)==2 and all(ISO.fullmatch(x) for x in a):
        lo,hi=map(date.fromisoformat,a)
        if lo<date(1901,1,1) or hi>date(2099,12,31) or lo>hi:raise ValueError("Invalid date interval")
        return lo,hi
    if kind=="datetime" and len(a)==4:  # The days, and the hours of each day.
        return parameters("date",",".join(a[:2]))+parameters("time",",".join(a[2:]))
    if kind=="derived" and a[0] in DERIVED and 2<=len(a)-1<=DERIVED[a[0]] and all(re.fullmatch(r"[A-Z]{1,3}",x,re.ASCII) for x in a[1:]):
        cols=tuple(column_index_from_string(x) for x in a[1:])
        if len(set(cols))!=len(cols) or max(cols)>128:raise ValueError("Invalid operands")
        return (a[0],*cols)
    if kind=="address" and len(a)==1 and a[0] in ADDRESS_PARTS:return tuple(a)
    if kind=="time" and len(a)==2 and all(CLOCK.fullmatch(x) for x in a) and a[0]<=a[1]:return tuple(a)
    if kind=="sum" and 1<=len(a)<=8 and all(re.fullmatch(r"[A-Z]{1,3}",x,re.ASCII) for x in a):
        cols=tuple(column_index_from_string(x) for x in a)
        if len(set(cols))!=len(cols) or max(cols)>128:raise ValueError("Invalid operands")
        return cols
    if kind in {"name","kana"} and a in (["family"],["given"]):return tuple(a)  # One part of a name that is split over two columns.
    raise ValueError("Invalid generator settings")

def _clock(n,parsed=()):
    """A time of day. Without a range, an ordinary hour of the day."""
    if not parsed:return time(8+n%12,n*35%60)
    lo,hi=(int(x[:2])*60+int(x[3:]) for x in parsed)
    # Five-minute steps, so that a timetable looks like one.
    minutes=lo if n==1 else hi if n==2 else lo+n*7919%((hi-lo)//5+1)*5
    return time(minutes//60,minutes%60)

def varied(kind,n,parsed,salt=0,person=0):
    # First two rows are lower/upper boundary cases; subsequent rows cover interior.
    if kind=="number" and parsed:
        lo,hi,places=parsed
        integer=lo if n==1 else hi if n==2 else lo+((n*7919+salt*104729)%(hi-lo+1))
        return integer if not places else integer/(10**places)
    if kind in {"date","datetime"}:
        lo,hi=parsed[:2] or (date(2000,1,1),date(2009,12,31))
        if len(parsed)==4:salt=0  # In and out on the same day.
        day=lo if n==1 else hi if n==2 else lo+timedelta(days=(n*37+salt*101)%((hi-lo).days+1))
        return day if kind=="date" else datetime.combine(day,_clock(n,parsed[2:]))
    if kind=="serial":return n
    if kind=="time":return _clock(n,parsed)
    # Above 1000 only to get away from source text (see below): a shape that no postal code has.
    if kind=="postal":return f"000-{n:04d}" if n<=1000 else f"0000-{(n-1)%1000:03d}"
    if kind in {"name","kana"}:
        jp=("太郎","花子","葵","蓮","結衣","陽","凛","湊")
        ka=("タロウ","ハナコ","アオイ","レン","ユイ","ハル","リン","ミナト")
        i=(n-1+person*3)%len(jp)  # Another person on the same row has another given name.
        # Numbers above 1000 are only used to get away from source text: change the fixed part too.
        block=min((n-1)//1000,3)
        family=(("架空","見本","例示","仮名") if kind=="name" else ("カクウ","ミホン","レイジ","カメイ"))[block]
        given=(jp if kind=="name" else ka)[i]
        if parsed:return f"{family if parsed[0]=='family' else given}{n:04d}"
        return f"{family} {given}{n:04d}"
    if kind=="address" and parsed:
        if parsed[0]=="prefecture":return f"架空県{n}" if n>1000 else ("架空県","見本県","例示県")[(n-1)%3]
        if parsed[0]=="city":return f"見本市{n}" if n>1000 else ("見本市","例示市","架空町","試作市","仮名町")[(n-1)%5]
        return f"サンプル町{(n-1)%9+1}丁目{n}番" if parsed[0]=="street" else f"サンプルビル{100+n}号"
    if kind=="address":
        return f"{'例示県架空市見本町' if n>1000 else '架空県見本市サンプル町'}{(n-1)%9+1}丁目{n}番"
    raise ValueError("Unsupported preset")
