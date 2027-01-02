import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from sheet_forge.core import inspect, generate, save_candidate, ForgeError, _check_zip

CANARY = "SYNTHETIC_PRIVATE_CANARY_9157"

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name)/"input.xlsx"
        w = Workbook()
        s = w.active
        s.title = CANARY
        s.append(["氏名","フリガナ","メール","電話番号","管理ID","備考"])
        s.append([CANARY,CANARY,CANARY,CANARY,CANARY,CANARY])
        s["A2"].comment = Comment(CANARY,CANARY)
        s["F2"].number_format = '"'+CANARY+'"'
        s["F2"].hyperlink = "https://example.invalid/"+CANARY
        s["F3"] = '="'+CANARY+'"'
        s.column_dimensions["G"].hidden = True
        s["G1"] = CANARY
        h = w.create_sheet("Hidden")
        h.sheet_state = "hidden"
        h["A1"] = CANARY
        w.properties.creator = CANARY
        w.save(self.src)
        w.close()

    def test_schema_and_fresh_output(self):
        before = hashlib.sha256(self.src.read_bytes()).digest()
        schema = inspect(self.src)
        self.assertEqual(len(schema.sheets),1)
        self.assertEqual([c.kind for c in schema.sheets[0].columns],
                         ["name","kana","email","phone","id","text"])
        self.assertNotIn(CANARY,json.dumps(schema.public_dict()))
        raw = generate(schema,3)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for n in z.namelist():
                self.assertNotIn(CANARY.encode(),z.read(n))
        w = load_workbook(io.BytesIO(raw))
        self.assertEqual(w.sheetnames,["Sheet_01"])
        self.assertEqual(w.active.max_row,4)
        self.assertEqual(w.active.max_column,6)
        self.assertEqual(w.active["C2"].value,"user0001@example.com")
        self.assertIsNone(w.active["A2"].comment)
        self.assertIsNone(w.active["F2"].hyperlink)
        self.assertFalse(any(c.data_type=="f" for row in w.active for c in row))
        w.close()
        self.assertEqual(before,hashlib.sha256(self.src.read_bytes()).digest())

    def test_overrides_and_no_overwrite(self):
        schema = inspect(self.src)
        raw = generate(schema,2,{(1,1):"blank",(1,2):"remove"})
        w = load_workbook(io.BytesIO(raw))
        self.assertEqual(w.active.max_column,5)
        self.assertIsNone(w.active["A2"].value)
        w.close()
        dst = Path(self.tmp.name)/"candidate.xlsx"
        save_candidate(raw,dst)
        with self.assertRaises(FileExistsError):
            save_candidate(raw,dst)
        with self.assertRaises(ForgeError):
            generate(schema,1001)
        with self.assertRaises(ForgeError):
            generate(schema,1,{(99,1):"id"})

    def test_invalid_zip(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b,"w") as z:
            z.writestr("../bad.xml","<x/>")
        with self.assertRaises(ForgeError):
            _check_zip(b.getvalue())

    def test_xml_entities(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b,"w") as z:
            z.writestr("bad.xml",'<!DOCTYPE x [<!ENTITY a "bad">]><x>&a;</x>')
        p=Path(self.tmp.name)/"bad.xlsx"
        p.write_bytes(b.getvalue())
        with self.assertRaises(ForgeError):
            inspect(p)

    def test_output_forbidden_part(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,"w") as z:
            z.writestr("xl/comments/comment1.xml","<x/>")
        with self.assertRaises(ForgeError):
            _check_zip(b.getvalue(),output=True)

if __name__ == "__main__":
    unittest.main()

class PackageAuditTests(unittest.TestCase):
    def rewrite(self, raw, path, transform):
        target=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(target,"w") as dst:
            for name in src.namelist():
                data=src.read(name)
                if name==path:
                    changed=transform(data)
                    self.assertNotEqual(changed,data,"Mutation did not change the fixture")
                    data=changed
                dst.writestr(name,data)
        return target.getvalue()

    def test_reject_unknown_sheet_relationship_and_output_elements(self):
        w=Workbook();w.active.append(["header"]);buf=io.BytesIO();w.save(buf);w.close()
        raw=buf.getvalue()
        _check_zip(raw,output=True)
        bad=self.rewrite(raw,"xl/_rels/workbook.xml.rels",lambda b:b.replace(b"/xl/worksheets/sheet1.xml",b"/xl/styles.xml"))
        with self.assertRaises(ForgeError):_check_zip(bad)
        bad=self.rewrite(raw,"xl/worksheets/sheet1.xml",lambda b:b.replace(b"</worksheet>",b'<extLst><ext uri="synthetic"/></extLst></worksheet>'))
        with self.assertRaises(ForgeError):_check_zip(bad,output=True)
        bad=self.rewrite(raw,"xl/workbook.xml",lambda b:b.replace(b"</workbook>",b'<definedNames><definedName name="Synthetic">1</definedName></definedNames></workbook>'))
        with self.assertRaises(ForgeError):_check_zip(bad,output=True)

    def test_output_formula_allowlist(self):
        w=Workbook();s=w.active;s.append([1,2,"=SUM(A1,B1)"])
        buf=io.BytesIO();w.save(buf);w.close()
        raw=buf.getvalue();_check_zip(raw,output=True)
        for formula in (b"SUM(A2,B1)",b"SUM(A1,C1)",b"SUM(C1,B1)",b"WEBSERVICE(&quot;https://example.invalid&quot;)",b"SUM(A1:C1)"):
            bad=self.rewrite(raw,"xl/worksheets/sheet1.xml",lambda b:b.replace(b"SUM(A1,B1)",formula))
            with self.assertRaises(ForgeError):_check_zip(bad,output=True)
