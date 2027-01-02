import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from openpyxl import load_workbook
from sheet_forge.core import ForgeError
from sheet_forge.studio import Project, Region, Field, Rule, build
from sheet_forge.schema_import import load_schema, decode
from sheet_forge.styles import SafeStyle

class SchemaImportTests(unittest.TestCase):
    def schema(self):
        fields=(Field(2,"number","0.00","",18,"点数",header_style=SafeStyle(bold=True,background="DDEBF7")),
                Field(3,"number","0","",15,"加点"),
                Field(4,"number","General","",15,"合計"),
                Field(5,"id","General","DDDD",16,"ID",numeric_id=True))
        r=Region(1,2,3,5,7,"架空帳票",fields,2,((2,3,3,3),),3,region_id=1,header_heights=(18,20),data_height=17)
        rules={(1,2):Rule("number",approved_label=True,parameters="-1.25,3.50,2"),(1,3):Rule("number",approved_label=True),(1,4):Rule("sum",approved_label=True,parameters="B,C"),(1,5):Rule("id","DDDD",True)}
        _,report=build(Project((r,),set(),set()),None,rules,{1},preserve_coordinates=True,preserve_palette=True)
        return json.loads(json.dumps(report["output_schema"]))
    def test_roundtrip(self):
        data=self.schema()
        imported=decode(data)
        raw,report=build(imported.project,None,imported.rules,imported.sheets,preserve_coordinates=True,preserve_palette=imported.styles)
        w=load_workbook(io.BytesIO(raw))
        try:
            s=w["架空帳票"]
            self.assertEqual(s["B4"].value,"点数")
            self.assertEqual(s["B5"].value,-1.25)
            self.assertEqual(s["D5"].value,"=SUM(B5,C5)")
            self.assertEqual(s["E5"].value,1000)
            self.assertIn("B3:C3",str(s.merged_cells))
            self.assertEqual(s.column_dimensions["B"].width,18)
            self.assertEqual(s.row_dimensions[4].height,20)
        finally:w.close()
        self.assertEqual(report["generated_rows"],[3])
    def test_old_v2(self):
        data=self.schema();s=data["sheets"][0];r=s["regions"][0]
        for k in ("header_heights","data_height"):
            s.pop(k);r.pop(k)
        for field in r["fields"]:
            for k in ("width","numeric_id","header_style","data_style"):field.pop(k)
        s["fields"]=copy.deepcopy(r["fields"])
        self.assertFalse(decode(data).styles)
    def test_reject_and_block(self):
        for bad in ("unknown","duplicate_column","oversize","formula"):
            data=self.schema();s=data["sheets"][0];r=s["regions"][0]
            if bad=="unknown":data["extra"]=True
            if bad=="duplicate_column":r["fields"][1]["column"]=2
            if bad=="oversize":r["rows"]=1001;s["rows"]=1001
            if bad=="formula":r["fields"][0]["formula"]="=1+1"
            s["fields"]=copy.deepcopy(r["fields"])
            with self.assertRaises(ForgeError):decode(data)
        data=self.schema();s=data["sheets"][0];r=s["regions"][0]
        r["fields"][0]["label"]="入学選考";s["fields"]=copy.deepcopy(r["fields"])
        imported=decode(data)
        with self.assertRaises(ForgeError):build(imported.project,None,imported.rules)
    def test_duplicate_json_key(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.json";p.write_text('{"schema_version":2,"schema_version":2}',encoding="utf-8")
            with self.assertRaises(ForgeError):load_schema(p)
    def test_multiline_heading_roundtrip(self):
        data=self.schema();s=data["sheets"][0];r=s["regions"][0]
        r["fields"][0]["label"]="点数\n（架空）";s["fields"]=copy.deepcopy(r["fields"])
        self.assertEqual(decode(data).project.regions[0].fields[0].label,"点数\n（架空）")
        r["fields"][0]["label"]="点数\x07";s["fields"]=copy.deepcopy(r["fields"])
        with self.assertRaises(ForgeError):decode(data)
    def test_generic_names_do_not_collide_with_themselves(self):
        # Structure saved with hidden headings used to stop as soon as headings were hidden again.
        from sheet_forge.privacy import build_protected
        data=self.schema();s=data["sheets"][0];r=s["regions"][0]
        s["sheet_name"]=r["sheet_name"]="Sheet_01"
        for i,f in enumerate(r["fields"],1):f["label"]=f"Field_{i:03d}"
        s["fields"]=copy.deepcopy(r["fields"])
        from dataclasses import replace
        imported=decode(data)
        self.assertTrue(build_protected(imported.project)[0])
        hidden={key:replace(rule,approved_label=False) for key,rule in imported.rules.items()}
        self.assertTrue(build(imported.project,2,hidden)[0])
