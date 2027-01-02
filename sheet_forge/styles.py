"""Safe, bounded style reconstruction. No source font names or custom style XML."""
from copy import copy
from dataclasses import dataclass
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

PALETTE=("000000","FFFFFF","444444","555555","D9D9D9","F2F2F2","DDEBF7",
         "BDD7EE","E2F0D9","FFF2CC","FCE4D6","F4CCCC","1F4E78","375623",
         "C00000","0070C0","808080","A0A0A0")
BORDERS={"thin","medium","thick","dotted","dashed","double","hair","dashDot","dashDotDot"}
def palette(color,default):
    if color is None or color.type!="rgb" or not isinstance(color.rgb,str):
        return default
    rgb=color.rgb[-6:].upper()
    try: source=tuple(int(rgb[i:i+2],16) for i in (0,2,4))
    except ValueError:return default
    return min(PALETTE,key=lambda p:sum((int(p[i:i+2],16)-source[j])**2 for j,i in enumerate((0,2,4))))

@dataclass(frozen=True)
class SafeStyle:
    bold: bool=False
    italic: bool=False
    size: int=11
    horizontal: str="general"
    vertical: str="center"
    wrap: bool=False
    foreground: str="000000"
    background: str|None=None
    borders: tuple=("", "", "", "")

def capture(cell,header=False):
    if cell is None:return SafeStyle()
    font=cell.font; align=cell.alignment
    sz=float(font.sz or 11)
    size=max(8,min(24,round(sz)))
    horizontal=align.horizontal if align.horizontal in {"general","left","center","right","justify","distributed","fill"} else "general"
    vertical=align.vertical if align.vertical in {"top","center","bottom","justify","distributed"} else "center"
    bg=palette(cell.fill.fgColor,None) if cell.fill.patternType=="solid" else None
    fg=palette(font.color,"000000")
    edges=tuple(e.style if e is not None and e.style in BORDERS else "" for e in (cell.border.left,cell.border.right,cell.border.top,cell.border.bottom))
    return SafeStyle(bool(font.bold),bool(font.italic),size,horizontal,vertical,bool(align.wrap_text),fg,bg,edges)

def apply(cell,style,color=False,header=False):
    cell.font=Font(name="Calibri",size=style.size,bold=style.bold,italic=style.italic,
                   color=style.foreground if color else ("FFFFFF" if header else "000000"))
    cell.fill=PatternFill("solid",fgColor=style.background) if color and style.background else (PatternFill("solid",fgColor="444444") if header and not color else PatternFill())
    cell.alignment=Alignment(horizontal=style.horizontal,vertical=style.vertical,wrap_text=style.wrap)
    sides=[Side(style=x,color="A0A0A0") if x else Side() for x in style.borders]
    cell.border=Border(left=sides[0],right=sides[1],top=sides[2],bottom=sides[3])

def apply_like(cell,first):
    """Reuse a finished cell style. Building openpyxl style objects per cell dominated large outputs."""
    cell._style=copy(first._style)

def height(value):
    try:return max(12,min(72,round(float(value or 15))))
    except (ValueError,TypeError,OverflowError):return 15
