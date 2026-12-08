"""Independently invented workbook for physical acceptance, never real data."""
from pathlib import Path
import sys
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.table import Table
from openpyxl.worksheet.datavalidation import DataValidation

def create(path):
    w=Workbook();s=w.active;s.title="架空テスト表"
    s.merge_cells("B2:D2");s["B2"]="基本項目"
    for c,v in zip("BCD",("管理ID","氏名","区分")):s[f"{c}3"]=v
    for n in range(1,6):
        for c,v in zip("BCD",(f"ZZ-{n:04d}",f"FictionalCanaryPerson{n}","SyntheticChoiceOne" if n%2 else "SyntheticChoiceTwo")):
            s[f"{c}{n+3}"]=v
    dv=DataValidation(type="list",formula1='"SyntheticChoiceOne,SyntheticChoiceTwo,SyntheticChoiceThree"')
    s.add_data_validation(dv);dv.add("D4:D8")
    for c,v in zip("FGH",("数量","単価","合計")):s[f"{c}3"]=v
    for n in range(1,5):
        r=n+3;s[f"F{r}"]=n*5;s[f"G{r}"]=n*20;s[f"H{r}"]=f"=F{r}*G{r}"
    for c in "BCDFGH":
        s[f"{c}3"].font=Font(bold=True,color="FFFFFF")
        s[f"{c}3"].fill=PatternFill("solid",fgColor="1F4E78")
        s.column_dimensions[c].width=22
    s.row_dimensions[3].height=24
    b=w.create_sheet("架空連絡先")
    b.append(["管理ID","フリガナ","メール","電話番号","郵便番号","日時"])
    from datetime import datetime
    for n in range(1,6):
        b.append([f"ZZ-{n:04d}",f"FictionalKana{n}",f"fixture{n}@example.invalid",f"000-0000-9{n:03d}",f"000-9{n:03d}",datetime(2002,1,n,12,0)])
    b.add_table(Table(displayName="SyntheticContactTable",ref="A1:F6"))
    try:
        with Path(path).open("xb") as f:w.save(f)
    finally:w.close()

if __name__=="__main__":
    if len(sys.argv)!=2:raise SystemExit("Usage: python -m sheet_forge.fixture new.xlsx")
    create(Path(sys.argv[1]))
