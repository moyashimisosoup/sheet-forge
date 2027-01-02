"""The Store layout, and the app's own update paths staying out of an installed package."""
import struct
import tempfile
import tkinter as tk
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch
from sheet_forge import package
from sheet_forge.gui import StudioApp
from sheet_forge.version import VERSION
from tools.msix import LOGOS, layout, manifest

FOUNDATION = "{http://schemas.microsoft.com/appx/manifest/foundation/windows10}"


class StorePackageTests(unittest.TestCase):
    def test_layout_holds_app_manifest_and_logos(self):
        with tempfile.TemporaryDirectory() as name:
            app, out = Path(name) / "app", Path(name) / "out"
            app.mkdir()
            self.assertRaises(SystemExit, layout, app, out, "Sheet.Forge", "CN=x", "x")
            (app / "SheetForge.exe").write_bytes(b"synthetic")
            layout(app, out, "Sheet.Forge", "CN=A & B, O=\"C\"", "A & B")
            root = ET.parse(out / "AppxManifest.xml").getroot()
            identity = root.find(FOUNDATION + "Identity")
            self.assertEqual((identity.get("Publisher"), identity.get("Version")), ("CN=A & B, O=\"C\"", VERSION + ".0"))
            self.assertEqual([c.get("Name") for c in root.find(FOUNDATION + "Capabilities")], ["runFullTrust"])
            uap = "{http://schemas.microsoft.com/appx/manifest/uap/windows10}"
            shown = [root.find(f"{FOUNDATION}Properties/{FOUNDATION}DisplayName").text, root.find(f".//{uap}VisualElements").get("DisplayName")]
            self.assertEqual(shown, ["Dummy Table Maker"] * 2)
            self.assertEqual(root.find(f".//{FOUNDATION}Application").get("Executable"), "SheetForge.exe")
            for file, size in LOGOS.items():
                data = (out / "Assets" / file).read_bytes()
                self.assertEqual(struct.unpack(">II", data[16:24]), (size, size))
            self.assertRaises(FileExistsError, layout, app, out, "Sheet.Forge", "CN=x", "x")

    def test_bad_identity_is_refused(self):
        for name, publisher, shown in (("a b", "CN=x", "x"), ("Sheet.Forge", "x", "x"), ("Sheet.Forge", "CN=x", " ")):
            self.assertRaises(ValueError, manifest, name, publisher, shown)

    def test_only_an_evaluation_setup_updates_itself(self):
        self.assertFalse(package.packaged())
        labels = {}
        for inside, evaluation in ((False, True), (True, True), (False, False), (True, False)):
            try:
                root = tk.Tk()
            except tk.TclError as exc:
                self.skipTest(f"no display: {exc}")
            root.withdraw()
            try:
                with patch("sheet_forge.gui.packaged", return_value=inside), patch("sheet_forge.gui.EVALUATION", evaluation):
                    app = StudioApp(root)
                menu = app.menu
                labels[inside, evaluation] = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) != "separator"]
                self.assertEqual(bool(app.update_btn.winfo_manager()), evaluation and not inside)
                self.assertFalse(app.updates and (inside or not evaluation))
            finally:
                root.destroy()
        self.assertIn("新しい版を確認する", labels.pop((False, True)))
        for quiet in labels.values():
            self.assertFalse([x for x in quiet if "版を" in x or "更新" in x or "配布" in x])
            self.assertIn("構造JSONから作る…", quiet)
