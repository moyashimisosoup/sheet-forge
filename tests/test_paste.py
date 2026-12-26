"""Copied cells: types, limits, and no source text in anything handed back."""
import io
import json
import os
import unittest
import zipfile
from datetime import date, time
from unittest.mock import patch
from openpyxl import load_workbook
from sheet_forge.core import ForgeError
from sheet_forge.paste import Clip, cf_html, for_clipboard, grid, grid_from_sheet_xml, grid_from_text, project_from_grid, read_value
from sheet_forge.plan import answer, default_rules, finish, questions

CANARY = "SYNTHETIC_PASTE_CANARY_4471"
SHEET_XML = """<?xml version="1.0"?><?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
<Styles><Style ss:ID="s1"><NumberFormat ss:Format="Short Date"/></Style><Style ss:ID="s2"><NumberFormat ss:Format="00000"/></Style></Styles>
<Worksheet ss:Name="Sheet1"><Table>
<Row><Cell><Data ss:Type="String">氏名</Data></Cell><Cell><Data ss:Type="String">入会日</Data></Cell><Cell><Data ss:Type="String">数量</Data></Cell><Cell><Data ss:Type="String">単価</Data></Cell><Cell><Data ss:Type="String">金額</Data></Cell><Cell><Data ss:Type="String">会員番号</Data></Cell></Row>
<Row><Cell><Data ss:Type="String">CANARY</Data></Cell><Cell ss:StyleID="s1"><Data ss:Type="DateTime">2024-04-01T00:00:00.000</Data></Cell><Cell><Data ss:Type="Number">2</Data></Cell><Cell><Data ss:Type="Number">30</Data></Cell><Cell ss:Formula="=RC[-2]*RC[-1]"><Data ss:Type="Number">60</Data></Cell><Cell ss:StyleID="s2"><Data ss:Type="Number">123</Data></Cell></Row>
<Row ss:Hidden="1"><Cell><Data ss:Type="String">HIDDEN</Data></Cell></Row>
<Row><Cell><Data ss:Type="String">CANARY2</Data></Cell><Cell ss:StyleID="s1"><Data ss:Type="DateTime">2024-04-02T00:00:00.000</Data></Cell><Cell><Data ss:Type="Number">3</Data></Cell><Cell><Data ss:Type="Number">40</Data></Cell><Cell ss:Formula="=RC[-2]*RC[-1]"><Data ss:Type="Number">120</Data></Cell><Cell ss:StyleID="s2"><Data ss:Type="Number">124</Data></Cell></Row>
</Table></Worksheet></Workbook>""".replace("CANARY", CANARY)


def default(project, rows=10, rules=None):
    return finish(project, rows, rules or default_rules(project))


class PasteTests(unittest.TestCase):
    def test_values_keep_their_type(self):
        for text, value in (("12", 12), ("0012", "0012"), ("1,234", 1234), ("¥1,200", 1200), ("12.5%", 0.125), ("2024/4/1", date(2024, 4, 1)),
                            ("2024年4月1日", date(2024, 4, 1)), ("9:05", time(9, 5)), ("TRUE", True), ("090-0000-1111", "090-0000-1111"), ("2024/13/1", "2024/13/1")):
            self.assertEqual(read_value(text).value, value, text)
        self.assertIsNone(read_value("  "))

    def test_text_clip_has_no_source_left(self):
        text = "氏名\tメール\t点数\n" + "".join(f"{CANARY}{i}\t{CANARY.lower()}{i}@example.invalid\t{i * 13}\n" for i in range(5))
        project = project_from_grid(*grid(Clip(text=text)))
        self.assertEqual([f.kind for f in project.regions[0].fields], ["name", "email", "number"])
        raw, report, _, _ = default(project)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for name in z.namelist():
                self.assertNotIn(CANARY.lower().encode(), z.read(name).lower())
        self.assertNotIn(CANARY.lower(), json.dumps(report).lower())
        w = load_workbook(io.BytesIO(raw))
        self.addCleanup(w.close)
        for shape in for_clipboard(w.active.iter_rows()):
            self.assertNotIn(CANARY.lower(), shape.lower())

    def test_excel_clip_types_and_formula(self):
        rows, merges = grid_from_sheet_xml(SHEET_XML.encode())
        self.assertEqual((len(rows), merges), (3, []))
        self.assertNotIn("HIDDEN", str(rows))
        project = project_from_grid(rows, merges)
        fields = project.regions[0].fields
        self.assertEqual([f.kind for f in fields], ["name", "date", "number", "number", "number", "id"])
        self.assertEqual(fields[4].formula_template[1], "=C2*D2")
        self.assertEqual((fields[5].pattern, fields[5].numeric_id), ("DDDDD", True))

    def test_broken_excel_clip_falls_back_to_text(self):
        rows, _ = grid(Clip(sheet_xml=b"<broken", text="氏名\t点数\n架名\t3\n"))
        self.assertEqual(rows[1][1].value, 3)

    def test_entities_are_not_expanded(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet">&a;</Workbook>'
        with self.assertRaises(Exception):
            grid_from_sheet_xml(bomb)

    def test_limits(self):
        for text in ("a\t" * 200 + "\n", "a\n" * 10001):
            with self.assertRaises(ForgeError) as caught:
                grid_from_text(text)
            self.assertEqual(caught.exception.code, "too_large")
        with self.assertRaises(ForgeError):
            grid_from_sheet_xml(SHEET_XML.replace('<Row ss:Hidden="1">', '<Row ss:Index="2000000">').encode())
        for text in ("", "ただの文章です"):
            with self.assertRaises(ForgeError) as caught:
                project_from_grid(*grid_from_text(text))
            self.assertEqual(caught.exception.code, "not_table")

    def test_records_without_a_heading_row(self):
        text = f"{CANARY}\t090-0000-1111\t40\nBetaPerson\t090-0000-2222\t55\nGammaPerson\t090-0000-3333\t61\n"
        rows, merges = grid_from_text(text)
        project = project_from_grid(rows, merges)
        question = questions(project)[0]
        self.assertEqual(question.key[0], "header")
        # Before any answer the first record must already be gone.
        raw, report, _, _ = default(project)
        self.assertNotIn(CANARY, json.dumps(report))
        without = project_from_grid(rows, merges, headings=False)
        self.assertEqual(without.regions[0].visible_rows, 3)
        self.assertFalse(without.regions[0].header_doubt)
        raw, report, _, _ = default(without)
        self.assertEqual(report["output_schema"]["sheets"][0]["fields"][0]["label"], "項目1")
        self.assertNotIn(CANARY, json.dumps(report))

    def test_no_file_and_no_socket(self):
        with patch("socket.socket", side_effect=AssertionError("socket")), patch("builtins.open", side_effect=AssertionError("file")):
            project_from_grid(*grid_from_text("氏名\t点数\n架名\t3\n架名2\t4\n"))

    def test_result_cannot_start_a_formula(self):
        from openpyxl import Workbook
        w = Workbook()
        self.addCleanup(w.close)
        s = w.active
        for i, value in enumerate(("=1+1", "+1", "@x", "-a", "通常", "a\tb"), 1):
            s.cell(1, i, value).data_type = "s"
        text, markup = for_clipboard(s.iter_rows())
        self.assertTrue(text.startswith("'=1+1\t'+1\t'@x\t'-a\t通常\t\"a\tb\""))
        self.assertNotIn(">=1+1", markup)

    def test_html_offsets(self):
        raw = cf_html("<table><tr><td>架空</td></tr></table>")
        start = int(raw.split(b"StartFragment:")[1][:10])
        end = int(raw.split(b"EndFragment:")[1][:10])
        self.assertEqual(raw[start:end].decode(), "<table><tr><td>架空</td></tr></table>")

    @unittest.skipUnless(os.name == "nt" and os.environ.get("SHEET_FORGE_CLIPBOARD_TEST") == "1", "replaces the clipboard; disposable machines only")
    def test_real_clipboard(self):
        import tkinter as tk
        from sheet_forge.paste import read_clipboard, write_clipboard
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        write_clipboard("氏名\t点数\r\n架名\t3\r\n", "<table></table>", root.winfo_id())
        self.assertEqual(read_clipboard(root.winfo_id()).text, "氏名\t点数\r\n架名\t3\r\n")


if __name__ == "__main__":
    unittest.main()
