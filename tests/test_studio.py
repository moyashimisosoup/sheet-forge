import io
import tempfile
import unittest
from pathlib import Path
from openpyxl import Workbook, load_workbook
from sheet_forge.core import ForgeError
from sheet_forge.studio import load_project,build,Rule,infer_pattern,pattern_value

class StudioTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.p=Path(d.name)/"synthetic.xlsx"
        w=Workbook()
        s=w.active
        s.title="OriginalSyntheticTitle"
        s["B3"]="管理ID"
        s["C3"]="氏名"
        s["B4"]="ZZ-0007"
        s["B5"]="ZZ-0008"
        s["C4"]="SyntheticPersonCanary"
        s.column_dimensions["B"].width=23
        h=w.create_sheet("SecondSyntheticTitle")
        h.append(["管理ID","備考"])
        h.append(["ZZ-0007","SyntheticMemoCanary"])
        w.save(self.p)
        w.close()
    def test_region_shape_link_and_labels(self):
        project=load_project(self.p,{1:"B3:C5",2:"A1:B2"})
        self.assertEqual(project.regions[0].fields[0].pattern,"UU-DDDD")
        self.assertNotIn("OriginalSyntheticTitle",str(project.schema()))
        raw,report=build(project,3,{(1,2):Rule("id","UU-DDDD",True,"person"),(2,1):Rule("id","UU-DDDD",False,"person")},{1})
        w=load_workbook(io.BytesIO(raw))
        self.assertEqual(w.sheetnames,["OriginalSyntheticTitle","Sheet_02"])
        self.assertEqual(w.worksheets[0]["A1"].value,"管理ID")
        self.assertEqual(w.worksheets[0]["A2"].value,w.worksheets[1]["A2"].value)
        self.assertEqual(w.worksheets[0]["A2"].value,"AA-0000")
        self.assertEqual(w.worksheets[0].column_dimensions["A"].width,23)
        self.assertEqual(report["status"],"review_required")
        w.close()
    def test_auto_and_rule_validation(self):
        p=load_project(self.p)
        self.assertEqual(p.regions[0].top,3)
        with self.assertRaises(ForgeError):
            build(p,1,{(999,1):Rule("name")})
        with self.assertRaises(ForgeError):
            build(p,1,{(1,2):Rule("id","DD",link="x"),(2,1):Rule("id","UU",link="x")})
    def test_pattern(self):
        self.assertEqual(infer_pattern(["AB001","CD002"]),"UUDDD")
        self.assertEqual(infer_pattern(["private!"]),"")
        self.assertEqual(pattern_value("DD",100),"99")
        with self.assertRaises(ForgeError):
            pattern_value("DD",101)
    def test_collision(self):
        p=load_project(self.p)
        p.sensitive.add("sample-0001")
        with self.assertRaises(ForgeError):
            build(p,1)
    def test_formula_label_literal(self):
        p=load_project(self.p)
        from dataclasses import replace
        r=p.regions[0]
        p.regions=(replace(r,fields=(replace(r.fields[0],label="=1+1"),)),)
        raw,_=build(p,1,{(1,2):Rule("id",approved_label=True)})
        w=load_workbook(io.BytesIO(raw))
        self.assertEqual(w.active["A1"].data_type,"s")
        w.close()

    def test_coordinates(self):
        p=load_project(self.p,{1:"B3:C5"})
        raw,report=build(p,3,preserve_coordinates=True)
        w=load_workbook(io.BytesIO(raw))
        self.assertIsNone(w.active["A1"].value)
        self.assertEqual(w.active["B3"].value,"Field_002")
        self.assertEqual(w.active["B4"].value,"AA-0000")
        self.assertEqual(w.active.max_row,6)
        self.assertTrue(report["preserve_coordinates"])
        w.close()

    def test_value_inference_and_literal_format(self):
        p=self.p.parent/"inference.xlsx"
        from openpyxl.styles import Font,Alignment,Border,Side
        w=Workbook()
        s=w.active
        s.append(["項目A","項目B","項目C"])
        s.append(["hidden@example.invalid","012-3456-7890","ZX-0123"])
        s["A1"].font=Font(bold=True,name="SyntheticFontCanary")
        s["A1"].alignment=Alignment(horizontal="center")
        s["A1"].border=Border(bottom=Side(style="thin"))
        w.save(p);w.close()
        project=load_project(p)
        self.assertEqual([f.kind for f in project.regions[0].fields],["email","phone","id"])
        raw,_=build(project,2)
        w=load_workbook(io.BytesIO(raw))
        self.assertTrue(w.active["A1"].font.bold)
        self.assertEqual(w.active["A1"].alignment.horizontal,"center")
        self.assertIsNotNone(w.active["A1"].border.bottom.style)
        self.assertNotEqual(w.active["A1"].font.name,"SyntheticFontCanary")
        w.close()

    def test_network_api_not_called_in_core(self):
        from unittest.mock import patch
        with patch("socket.socket",side_effect=AssertionError("unexpected socket")),patch("socket.create_connection",side_effect=AssertionError("unexpected connection")):
            p=load_project(self.p)
            raw,_=build(p,2)
            self.assertTrue(raw)

    def test_merged_header_and_original_counts(self):
        p=self.p.parent/"merged.xlsx"
        w=Workbook();s=w.active
        s.merge_cells("B2:C2");s["B2"]="SyntheticSecretGroup"
        s.merge_cells("D2:D3");s["D2"]="管理ID"
        s["B3"]="氏名";s["C3"]="区分"
        s["B4"]="FictionalPersonCanary";s["C4"]="Red";s["D4"]=123
        s["B5"]="AnotherPersonCanary";s["C5"]="Blue";s["D5"]=124
        s["D4"].number_format="00000";s["D5"].number_format="00000"
        w.save(p);w.close()
        project=load_project(p)
        self.assertEqual(project.regions[0].header_depth,2)
        self.assertEqual(project.regions[0].fields[1].category_count,2)
        self.assertTrue(project.regions[0].fields[2].numeric_id)
        raw,report=build(project,None,preserve_coordinates=True)
        w=load_workbook(io.BytesIO(raw))
        self.assertEqual(set(map(str,w.active.merged_cells.ranges)),{"B2:C2","D2:D3"})
        self.assertEqual(w.active["D4"].value,0)
        self.assertEqual(w.active["D4"].number_format,"00000")
        self.assertEqual(w.active["C4"].value,"Group-1")
        self.assertEqual(w.active["C5"].value,"Group-2")
        self.assertNotEqual(w.active["B2"].value,"SyntheticSecretGroup")
        self.assertEqual(report["generated_rows"],[2]);w.close()
        raw,_=build(project,3,{(1,3):Rule("remove")})
        w=load_workbook(io.BytesIO(raw))
        self.assertEqual(set(map(str,w.active.merged_cells.ranges)),{"B1:B2"});w.close()
    def test_manual_layout_recovery_and_collision(self):
        from sheet_forge.studio import scan_layouts
        p=self.p.parent/"manual.xlsx"
        w=Workbook();s=w.active
        s["A1"]="氏名";s["A2"]="Sample";s["B1"]="備考";s["B2"]="OtherSynthetic"
        s.merge_cells("A4:B4");s["A4"]="DoNotCopy"
        w.save(p);w.close()
        with self.assertRaises(ForgeError):load_project(p)
        self.assertEqual(scan_layouts(p)[0][2],"A1:B4")
        project=load_project(p,{1:"A1:B2"},{1:1})
        project.sensitive.add("sample")
        with self.assertRaises(ForgeError):build(project,1)
        project.sensitive.remove("sample")
        project.sensitive.add("氏名")
        with self.assertRaises(ForgeError):build(project,1,{(1,1):Rule("name",approved_label=True),(1,2):Rule("text",approved_label=True)})

    def test_inline_list_and_relations(self):
        from openpyxl.worksheet.datavalidation import DataValidation
        p=self.p.parent/"relation.xlsx"
        w=Workbook();a=w.active;a.append(["管理ID","区分"])
        a.append(["ZZ-0101","SyntheticOptionA"]);a.append(["ZZ-0102","SyntheticOptionB"])
        dv=DataValidation(type="list",formula1='"SyntheticOptionA,SyntheticOptionB,SyntheticOptionC"')
        a.add_data_validation(dv);dv.add("B2:B3")
        b=w.create_sheet("Children");b.append(["管理ID","備考"])
        for i in range(5):b.append(["ZZ-0101","SyntheticDetail"+str(i)])
        w.save(p);w.close()
        project=load_project(p)
        self.assertEqual(project.regions[0].fields[1].category_count,3)
        raw,report=build(project,None,{(1,1):Rule("id","UU-DDDD",link="group",link_role="primary"),(2,1):Rule("id","UU-DDDD",link="group",link_role="foreign"),(2,2):Rule("text",blank_every=2)})
        w=load_workbook(io.BytesIO(raw));a,b=w.worksheets
        self.assertEqual([b.cell(i,1).value for i in range(2,7)],["AA-0000","AA-0001","AA-0000","AA-0001","AA-0000"])
        self.assertEqual(a.data_validations.dataValidation[0].formula1,'"Group-1,Group-2,Group-3"')
        self.assertIsNone(b["B3"].value)
        self.assertEqual(report["output_schema"]["sheets"][1]["fields"][0]["link_group"],1)
        self.assertNotIn("SyntheticOption",str(report))
        w.close()
        with self.assertRaises(ForgeError):build(project,None,{(2,1):Rule("id","UU-DDDD",link="group",link_role="foreign")})

    def test_id_collision_offsets(self):
        p=self.p.parent/"ids.xlsx"
        w=Workbook();s=w.active
        s.append(["管理ID","番号"])
        s.append(["AA-0000",0]);s.append(["AA-0001",1])
        s["B2"].number_format="000";s["B3"].number_format="000"
        w.save(p);w.close()
        project=load_project(p);raw,_=build(project,2)
        w=load_workbook(io.BytesIO(raw));s=w.active
        self.assertEqual([s["A2"].value,s["A3"].value],["AA-0002","AA-0003"])
        self.assertEqual([s["B2"].value,s["B3"].value],[2,3]);w.close()

    def test_explicit_retention_and_scoped_audit(self):
        p=self.p.parent/"retention.xlsx"
        w=Workbook();s=w.active;s.append(["区分","備考"])
        s.append(["ApprovedSyntheticCategory","ConfidentialSyntheticMemo"])
        s.append(["AnotherApprovedCategory","PrivateSyntheticMemo"])
        w.save(p);w.close()
        project=load_project(p)
        with self.assertRaises(ForgeError):build(project,None,{(1,1):Rule("retain")})
        with self.assertRaises(ForgeError):build(project,3,{(1,1):Rule("retain",approved_retention=True)})
        raw,report=build(project,None,{(1,1):Rule("retain",approved_retention=True)})
        w=load_workbook(io.BytesIO(raw));self.assertEqual(w.active["A2"].value,"ApprovedSyntheticCategory")
        self.assertNotEqual(w.active["B2"].value,"ConfidentialSyntheticMemo")
        self.assertEqual(report["retained_columns"],1)
        self.assertNotIn("ApprovedSyntheticCategory",str(report));w.close()
        # Retaining the value in one cell must not exempt that source text elsewhere.
        from dataclasses import replace
        reg=project.regions[0];project.regions=(replace(reg,fields=(reg.fields[0],replace(reg.fields[1],label="ApprovedSyntheticCategory"))),)
        with self.assertRaises(ForgeError):build(project,None,{(1,1):Rule("retain",approved_retention=True),(1,2):Rule("text",approved_label=True)})
    def test_retention_rejects_formula(self):
        p=self.p.parent/"formula.xlsx"
        w=Workbook();w.active.append(["備考"]);w.active.append(["=1+1"]);w.save(p);w.close()
        project=load_project(p)
        with self.assertRaises(ForgeError):build(project,None,{(1,1):Rule("retain",approved_retention=True)})

    def test_multiple_regions_same_sheet(self):
        p=self.p.parent/"multi.xlsx"
        w=Workbook();s=w.active
        s["A1"]="管理ID";s["A2"]="ZZ-0101";s["A3"]="ZZ-0102"
        s["D1"]="区分";s["D2"]="SyntheticAlpha";s["D3"]="SyntheticBeta"
        s["A6"]="備考";s["A7"]="SyntheticNote"
        w.save(p);w.close()
        project=load_project(p,{1:["A1:A3","D1:D3","A6:A7"]},{1:[1,1,1]})
        self.assertEqual(len({r.key for r in project.regions}),3)
        r1,r2,r3=project.regions
        raw,report=build(project,None,{(r3.key,1):Rule("blank")},preserve_coordinates=True)
        w=load_workbook(io.BytesIO(raw));self.assertEqual(len(w.worksheets),1)
        self.assertEqual(w.active["A2"].value,"AA-0000")
        self.assertEqual(w.active["D2"].value,"Group-1")
        self.assertIsNone(w.active["A7"].value)
        self.assertEqual(len(report["output_schema"]["sheets"][0]["regions"]),3)
        self.assertEqual(report["regions"],3);w.close()
        with self.assertRaises(ForgeError):build(project,6,preserve_coordinates=True)
        raw,report=build(project,6,preserve_coordinates=False)
        w=load_workbook(io.BytesIO(raw));self.assertEqual(len(w.worksheets),1)
        self.assertEqual(w.active["A10"].value,"Group-1");w.close()
        with self.assertRaises(ForgeError):load_project(p,{1:["A1:A3","A2:A6"]})

    def test_approved_heading_is_not_global_exemption(self):
        from dataclasses import replace
        project=load_project(self.p,{1:"B3:C5"})
        r=project.regions[0]
        project.regions=(replace(r,fields=(replace(r.fields[0],label="Sample-0001"),r.fields[1])),)
        project.headings.add("sample-0001")
        with self.assertRaises(ForgeError):build(project,1,{(1,2):Rule("id",approved_label=True),(1,3):Rule("text")})

    def test_safe_styles_and_region_counts(self):
        from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
        p=self.p.parent/"styles.xlsx"
        w=Workbook();s=w.active
        s["A1"]="点数";s["A2"]=0.5
        s["A1"].font=Font(name="SyntheticSecretFont",size=18,bold=True,italic=True,color="FFFFFF")
        s["A1"].fill=PatternFill("solid",fgColor="1F4E78")
        s["A1"].alignment=Alignment(horizontal="center",wrap_text=True)
        s["A2"].border=Border(bottom=Side(style="double",color="FF0000"))
        s["A2"].number_format="0.00%"
        s.row_dimensions[1].height=32;s.row_dimensions[2].height=24
        s["C1"]="備考";s["C2"]="SyntheticNote"
        w.save(p);w.close()
        project=load_project(p,{1:["A1:A2","C1:C2"]})
        r1,r2=project.regions
        raw,report=build(project,3,region_rows={r1.key:2,r2.key:4},preserve_coordinates=True,preserve_palette=True)
        w=load_workbook(io.BytesIO(raw));s=w.active
        self.assertEqual(s["A1"].font.name,"Calibri")
        self.assertEqual(s["A1"].font.sz,18)
        self.assertTrue(s["A1"].font.italic)
        self.assertTrue(s["A1"].alignment.wrap_text)
        self.assertEqual(s["A1"].fill.fgColor.rgb[-6:],"1F4E78")
        self.assertEqual(s["A2"].border.bottom.style,"double")
        self.assertEqual(s["A2"].number_format,"0.00%")
        self.assertAlmostEqual(s["A2"].value,.07)
        self.assertEqual(s.row_dimensions[1].height,32)
        self.assertEqual(s.row_dimensions[2].height,24)
        self.assertEqual(report["generated_rows"],[2,4])
        self.assertEqual(s["C5"].value,"Sample-0004")
        w.close()
        with self.assertRaises(ForgeError):build(project,1,region_rows={999:1})

    def test_boundary_presets_and_generated_sum(self):
        p=self.p.parent/"presets.xlsx"
        w=Workbook();s=w.active
        s.append(["数量","単価","合計","郵便番号","日付","時刻"])
        s.append([5,20,"=A2*B2","999-9999","SyntheticDate","SyntheticTime"])
        w.save(p);w.close()
        project=load_project(p)
        rules={(1,1):Rule("number",parameters="-10,10,2"),(1,2):Rule("number",parameters="1,3,0"),(1,3):Rule("sum",parameters="A,B"),(1,4):Rule("postal"),(1,5):Rule("date",parameters="2000-02-01,2000-02-29"),(1,6):Rule("time",parameters="08:30,17:45")}
        raw,report=build(project,3,rules)
        w=load_workbook(io.BytesIO(raw));s=w.active
        self.assertEqual(s["A2"].value,-10)
        self.assertEqual(s["A3"].value,10)
        self.assertEqual(s["A2"].number_format,"0.00")
        self.assertEqual(s["C2"].value,"=SUM(A2,B2)")
        self.assertEqual(s["C3"].data_type,"f")
        self.assertEqual(s["D2"].value,"000-0001")
        self.assertEqual(s["E2"].value.date().isoformat(),"2000-02-01")
        self.assertEqual(s["E3"].value.date().isoformat(),"2000-02-29")
        self.assertEqual(["08:30","17:45"],[s[x].value.strftime("%H:%M") for x in ("F2","F3")])
        for invalid in ("17:45,08:30","08:30","24:00,25:00","8:30,9:00"):
            with self.assertRaises(ForgeError):build(project,2,{**rules,(1,6):Rule("time",parameters=invalid)})
        self.assertEqual(report["generated_formulas"],3)
        w.close()
        for invalid in ("A,C","A,A","A,Z","A,[external]B","A,B2"):
            with self.assertRaises(ForgeError):build(project,2,{**rules,(1,3):Rule("sum",parameters=invalid)})
        with self.assertRaises(ForgeError):build(project,2,{**rules,(1,1):Rule("number",parameters="2,1,0")})
        with self.assertRaises(ForgeError):build(project,2,{**rules,(1,2):Rule("retain",approved_retention=True)})

    def test_proposals_and_acceptance_fixture(self):
        from sheet_forge.fixture import create
        from sheet_forge.studio import scan_layouts
        p=self.p.parent/"acceptance.xlsx";create(p)
        suggested=scan_layouts(p,proposals=True)
        self.assertEqual(suggested[1][2],[("A1:F6",1)])
        self.assertEqual(suggested[0][2],[("B2:D8",2),("F3:H7",1)])
        selected={i:[a for a,b in v] for i,_,v in suggested}
        depths={i:[b for a,b in v] for i,_,v in suggested}
        project=load_project(p,selected,depths)
        raw,report=build(project,None,preserve_coordinates=True)
        self.assertEqual(report["regions"],3)
        self.assertEqual(report["sheets"],2)
        self.assertNotIn("FictionalCanaryPerson",str(report))

    def test_numeric_rule_does_not_reuse_date_format(self):
        p=self.p.parent/"dateformat.xlsx"
        from datetime import datetime
        w=Workbook();s=w.active;s.append(["年月日","管理ID"])
        s.append([datetime(2010,1,1),"ZZ-0001"]);s["A2"].number_format="yyyy-mm-dd"
        w.save(p);w.close()
        project=load_project(p)
        raw,_=build(project,2,{(1,1):Rule("number",parameters="1,9,0")})
        w=load_workbook(io.BytesIO(raw));s=w.active
        self.assertEqual(s["A2"].value,1);self.assertEqual(s["A2"].number_format,"0")
        self.assertEqual(s["B2"].number_format,"@");w.close()

    def test_structure_protection_and_local_notices(self):
        from sheet_forge.privacy import build_protected,notices,standard_rules
        from openpyxl.comments import Comment
        from openpyxl.styles import Font
        from openpyxl.worksheet.datavalidation import DataValidation
        import json
        p=self.p.parent/"protection.xlsx"
        w=Workbook();s=w.active;s.title="社外秘_見本"
        s["D4"]="管理ID";s["E4"]="原価率";s["F4"]="SyntheticLabel"
        s["D5"]="ZX-0042";s["E5"]="=10*0.37";s["F5"]="SyntheticOption"
        s["F5"].comment=Comment("SyntheticComment","SyntheticAuthor")
        s["F5"].hyperlink="https://example.invalid/fixture"
        s["D4"].font=Font(name="SyntheticFont",size=23,bold=True)
        s.column_dimensions["D"].width=36
        dv=DataValidation(type="list",formula1='"SyntheticOption,OtherSynthetic"')
        s.add_data_validation(dv);dv.add("F5:F5")
        h=w.create_sheet("Hidden");h.sheet_state="hidden";h["A1"]="SyntheticHidden"
        w.save(p);w.close()
        project=load_project(p)
        self.assertTrue({"labels","formulas","comments","external","choices","hidden"}<=project.notices)
        self.assertNotIn("Synthetic",str(notices(project)))
        raw,report=build_protected(project)
        w=load_workbook(io.BytesIO(raw));s=w.active
        self.assertEqual(s.title,"Sheet_01")
        self.assertEqual(s["A1"].value,"Field_001")
        self.assertEqual(s.max_row,11);self.assertEqual(s.max_column,3)
        self.assertEqual(s.column_dimensions["A"].width,15)
        self.assertEqual(s["A1"].font.sz,11)
        self.assertFalse(s.data_validations.dataValidation)
        self.assertFalse(any(c.data_type=="f" for row in s for c in row))
        self.assertEqual(report["generated_rows"],[10])
        self.assertNotIn("Synthetic",json.dumps(report))
        self.assertNotIn("notices",json.dumps(report))
        w.close()
        with self.assertRaises(ForgeError):standard_rules(project,{(1,4):Rule("retain",approved_retention=True)})

    def test_ordinary_grade_formulas_and_admissions_gate(self):
        from sheet_forge.privacy import risks,build_protected
        p=self.p.parent/"grade.xlsx"
        w=Workbook();s=w.active;s.title="成績評価基準"
        s.append(["得点","課題","評定算出"]);s.append([40,60,"=ROUND(AVERAGE(A2:B2)*0.9,0)"]);s.append([50,70,"=ROUND(AVERAGE(A3:B3)*0.9,0)"])
        w.save(p);w.close()
        project=load_project(p);self.assertEqual(risks(project),[])
        self.assertTrue(project.regions[0].fields[2].formula_template)
        raw,_=build(project,3,{(1,1):Rule("number"),(1,2):Rule("number"),(1,3):Rule("formula",approved_formula=True)})
        w=load_workbook(io.BytesIO(raw));s=w.active
        self.assertEqual(s["C4"].value,"=ROUND(AVERAGE(A4:B4)*0.9,0)")
        w.close()
        with self.assertRaises(ForgeError):build(project,3,{(1,3):Rule("formula")})
        w=load_workbook(p);w.create_sheet("合否判定").sheet_state="hidden";w.save(p);w.close()
        project=load_project(p);self.assertIn("decision_block",project.notices)
        with self.assertRaises(ForgeError):build(project,3)
        with self.assertRaises(ForgeError):build_protected(project)
    def test_formula_reject_external_and_nonuniform(self):
        from sheet_forge.formula import validate,translate
        for value in ('=WEBSERVICE("https://example.invalid")','=A2+Sheet2!B2','=INDIRECT(A2)','=A3+B2','=A2+C2','=A2+"secret"','=SUM(A2:C2)','=A2^100'):
            with self.assertRaises(ValueError):validate(value,2,lambda c:c in {1,2})
        self.assertEqual(translate("=IF(A2>=60,ROUND(A2*0.9,0),B2)",2,7,{1:3,2:4},lambda c:c in {1,2}),"=IF(C7>=60,ROUND(C7*0.9,0),D7)")
