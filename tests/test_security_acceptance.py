"""Independent synthetic canaries and actual Linux network namespace acceptance."""
import hashlib
import io
import json
import os
import socket
import tempfile
import unittest
import zipfile
from pathlib import Path
from openpyxl import Workbook,load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from sheet_forge.studio import load_project,build

class SecurityAcceptance(unittest.TestCase):
    def test_all_parts_synthetic_canaries(self):
        canary="SYNTHETIC_LEAK_CANARY_61730"
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"synthetic.xlsx"
            w=Workbook();s=w.active;s.title=canary
            s.append(["氏名","備考","区分"])
            s.append([canary+"PERSON",canary+"MEMO",canary+"OPTION"])
            s["B2"].comment=Comment(canary+"COMMENT",canary+"AUTHOR")
            s["B2"].hyperlink="https://example.invalid/"+canary
            s["B2"].font=Font(name=canary+"FONT")
            s["B2"].number_format='"'+canary+'FORMAT"'
            s["B3"]='="'+canary+'FORMULA"'
            s.oddHeader.center.text=canary+"HEADER"
            s.oddFooter.center.text=canary+"FOOTER"
            w.properties.creator=canary+"CREATOR"
            w.defined_names.add(DefinedName(canary+"NAME",attr_text="'"+canary+"'!$A$2"))
            dv=DataValidation(type="list",formula1='"'+canary+'OPTION,'+canary+'OTHER"')
            s.add_data_validation(dv);dv.add("C2:C3")
            s.column_dimensions["D"].hidden=True;s["D1"]=canary+"HIDDEN_COL"
            s.row_dimensions[4].hidden=True;s["A4"]=canary+"HIDDEN_ROW"
            hidden=w.create_sheet("Hidden");hidden.sheet_state="hidden";hidden["A1"]=canary+"HIDDEN_SHEET"
            w.save(p);w.close()
            before=hashlib.sha256(p.read_bytes()).digest()
            project=load_project(p)
            raw,report=build(project,3)
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for name in z.namelist():
                    self.assertNotIn(canary.encode(),z.read(name))
            self.assertNotIn(canary,json.dumps(project.schema()))
            self.assertNotIn(canary,json.dumps(report))
            self.assertEqual(before,hashlib.sha256(p.read_bytes()).digest())
            w=load_workbook(io.BytesIO(raw))
            self.assertEqual(len(w.worksheets),1)
            self.assertFalse(any(c.data_type=="f" or c.comment or c.hyperlink for row in w.active for c in row))
            w.close()

    @unittest.skipUnless(os.environ.get("SHEET_FORGE_NETNS")=="1","dedicated Linux namespace only")
    def test_network_namespace(self):
        # sysfs can expose the namespace of its mount, not this process.
        self.assertNotEqual(str(Path("/proc/self/ns/net").readlink()),os.environ["SHEET_FORGE_HOST_NETNS"])
        self.assertEqual({name for _,name in socket.if_nameindex()},{"lo"})
        # With no routes, procfs may return an empty file or a header only.
        for line in Path("/proc/self/net/route").read_text().splitlines():
            if line.strip() and not line.startswith("Iface"):
                self.assertEqual(line.split()[0],"lo")
        for line in Path("/proc/self/net/ipv6_route").read_text().splitlines():
            self.assertEqual(line.split()[-1],"lo")
