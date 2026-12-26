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
            for file, size in LOGOS.items():
                data = (out / "Assets" / file).read_bytes()
                self.assertEqual(struct.unpack(">II", data[16:24]), (size, size))
            self.assertRaises(FileExistsError, layout, app, out, "Sheet.Forge", "CN=x", "x")

    def test_bad_identity_is_refused(self):
        for name, publisher, shown in (("a b", "CN=x", "x"), ("Sheet.Forge", "x", "x"), ("Sheet.Forge", "CN=x", " ")):
            self.assertRaises(ValueError, manifest, name, publisher, shown)

    def test_updates_are_left_to_the_store(self):
        self.assertFalse(package.packaged())
        labels = {}
        for inside in (False, True):
            try:
                root = tk.Tk()
            except tk.TclError as exc:
                self.skipTest(f"no display: {exc}")
            root.withdraw()
            try:
                with patch("sheet_forge.gui.packaged", return_value=inside):
                    app = StudioApp(root)
                menu = app.menu
                labels[inside] = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) != "separator"]
                self.assertEqual(bool(app.update_btn.winfo_manager()), not inside)
            finally:
                root.destroy()
        self.assertIn("新しい版を確認する", labels[False])
        self.assertFalse([x for x in labels[True] if "版を" in x or "更新" in x or "配布" in x])
        self.assertIn("構造JSONから作る…", labels[True])
