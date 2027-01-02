"""Restricted numeric Excel formula grammar; never evaluates original expressions.
Only same-row numeric cells, bounded numeric literals and fixed pure functions.
No names, strings, sheets, external references, arrays, or formula dependencies.
"""
import re
from openpyxl.utils.cell import column_index_from_string,get_column_letter

TOKEN=re.compile(r"\s*([A-Za-z]+\$?[1-9][0-9]{0,4}|\$[A-Za-z]+\$?[1-9][0-9]{0,4}|[A-Za-z][A-Za-z0-9_]*|(?:[0-9]{1,9}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})|<=|>=|<>|[+\-*/%=<>,():])",re.ASCII)
REF=re.compile(r"(\$?)([A-Za-z]{1,3})(\$?)([1-9][0-9]{0,4})\Z",re.ASCII)
NUM=re.compile(r"(?:[0-9]{1,9}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})\Z",re.ASCII)
FUNCTIONS={"SUM":(1,16),"AVERAGE":(1,16),"MIN":(1,16),"MAX":(1,16),"COUNT":(1,16),"ROUND":(2,2),"ROUNDUP":(2,2),"ROUNDDOWN":(2,2),"IF":(3,3),"ABS":(1,1),"INT":(1,1),"AND":(1,16),"OR":(1,16),"IFERROR":(2,2)}
AGG={"SUM","AVERAGE","MIN","MAX","COUNT"}
class Parser:
    def __init__(self,expr,row,allow):
        if not isinstance(expr,str) or not expr.startswith("=") or len(expr)>512:raise ValueError("Unsupported formula")
        self.tokens=[]; self.i=0; self.depth=0;self.refs=set();self.row=row;self.allow=allow
        value=expr[1:].strip(); pos=0
        while pos<len(value):
            m=TOKEN.match(value,pos)
            if not m:raise ValueError("Unsupported formula token")
            self.tokens.append(m.group(1).upper());pos=m.end()
        if not self.tokens or len(self.tokens)>160:raise ValueError("Formula size")
    def peek(self):return self.tokens[self.i] if self.i<len(self.tokens) else ""
    def take(self):
        v=self.peek()
        if not v:raise ValueError("Incomplete formula")
        self.i+=1;return v
    def accept(self,v):
        if self.peek()==v:self.i+=1;return True
        return False
    def expect(self,v):
        if not self.accept(v):raise ValueError("Formula syntax")
    def ref(self,t):
        m=REF.fullmatch(t)
        if not m or int(m[4])!=self.row:raise ValueError("Same-row references required")
        col=column_index_from_string(m[2])
        if not 1<=col<=128 or not self.allow(col):raise ValueError("Non-numeric or missing operand")
        self.refs.add(col)
        return col
    def expression(self):
        self.depth+=1
        if self.depth>24:raise ValueError("Formula depth")
        self.add()
        if self.peek() in ("=","<>","<",">","<=",">="):self.take();self.add()
        self.depth-=1
    def add(self):
        self.mul()
        while self.peek() in ("+","-"):self.take();self.mul()
    def mul(self):
        self.atom()
        while self.peek() in ("*","/"):self.take();self.atom()
    def atom(self):
        while self.peek() in ("+","-"):self.take()
        t=self.take()
        if t=="(":self.expression();self.expect(")")
        elif NUM.fullmatch(t):pass
        elif REF.fullmatch(t):self.ref(t)
        elif t in FUNCTIONS:
            self.expect("(");count=0
            while True:
                if t in AGG and self.i+2<len(self.tokens) and REF.fullmatch(self.peek()) and self.tokens[self.i+1]==":":
                    first=self.ref(self.take());self.expect(":");last=self.ref(self.take())
                    if first>last or last-first>127:raise ValueError("Range bounds")
                    for c in range(first,last+1):
                        if not self.allow(c):raise ValueError("Unsafe range")
                        self.refs.add(c)
                else:self.expression()
                count+=1
                if not self.accept(","):break
            self.expect(")")
            lo,hi=FUNCTIONS[t]
            if not lo<=count<=hi:raise ValueError("Function arity")
        else:raise ValueError("Unsupported formula")
        self.accept("%")
    def parse(self):
        self.expression()
        if self.peek() or not self.refs:raise ValueError("Formula requires numeric operands")
        return self.refs

def validate(expr,row,allow):
    return Parser(expr,row,allow).parse()

def translate(expr,source_row,dest_row,mapping,allow):
    refs=validate(expr,source_row,allow)
    if not refs<=set(mapping):raise ValueError("Missing operand")
    # A range cannot silently change membership when columns are compacted.
    for a,b in zip(sorted(refs),sorted(refs)[1:]):
        if b==a+1 and mapping[b]!=mapping[a]+1:raise ValueError("Changed range")
    def sub(m):
        token=m.group(0)
        r=REF.fullmatch(token)
        if not r:return token
        col=column_index_from_string(r[2])
        # Absolute row references cannot be extrapolated safely.
        if r[3] and source_row!=dest_row:raise ValueError("Absolute row unsupported for translation")
        return r[1]+get_column_letter(mapping[col])+r[3]+str(dest_row)
    # Token-level translation so function names such as LOG10 cannot masquerade as references.
    parts=[];pos=0;raw=expr[1:].strip()
    while pos<len(raw):
        m=TOKEN.match(raw,pos)
        if not m:raise ValueError("Unsupported formula")
        parts.append(sub(re.match(r".+",m.group(1))));pos=m.end()
    output="="+"".join(parts)
    validate(output,dest_row,lambda c:c in {mapping[x] for x in refs})
    return output

def template(cells,columns,own):
    """Uniform row-relative pattern only, with no source literal data or cached value."""
    if not cells or any(c.data_type!="f" or not isinstance(c.value,str) for c in cells):return None
    allowed=lambda c:c in columns and c!=own
    mapping={c:c for c in columns}
    first=cells[0]
    try:
        canonical=translate(first.value,first.row,1,mapping,allowed).upper()
        if any(translate(c.value,c.row,1,mapping,allowed).upper()!=canonical for c in cells[1:]):return None
        return (first.row,first.value)
    except (ValueError,TypeError,OverflowError):return None
