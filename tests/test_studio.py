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
