"""Lay out a Microsoft Store (MSIX) package from a built app folder. Packing and signing happen elsewhere.

python tools/msix.py APP_DIR OUT_DIR --name IDENTITY --publisher "CN=..." --display-publisher NAME

The three identity values come from Partner Center (Product identity). The Store refuses other values.
"""
import argparse
import re
import shutil
import sys
from pathlib import Path
from xml.sax.saxutils import quoteattr, escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sheet_forge.icon import png
from sheet_forge.version import EVALUATION, NAME, VERSION

# The unplated names keep Windows from drawing a coloured square behind the icon on the taskbar.
SIZES = (16, 24, 32, 48, 256)
LOGOS = {"StoreLogo.png": 50, "Square44x44Logo.png": 44, "Square150x150Logo.png": 150,
         **{f"Square44x44Logo.targetsize-{n}{form}.png": n for n in SIZES for form in ("", "_altform-unplated", "_altform-lightunplated")}}


def manifest(name, publisher, shown, version=VERSION):
    if not re.fullmatch(r"[A-Za-z0-9.-]{3,50}", name):
        raise ValueError("Invalid identity name")
    if not re.fullmatch(r"CN=[^\r\n]{1,200}", publisher) or not shown.strip():
        raise ValueError("Invalid publisher")
    # The Store reserves the fourth number.
    return f"""<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
  xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
  xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
  IgnorableNamespaces="uap rescap">
  <Identity Name={quoteattr(name)} Publisher={quoteattr(publisher)} Version="{version}.0" ProcessorArchitecture="x64" />
  <Properties>
    <DisplayName>{NAME}</DisplayName>
    <PublisherDisplayName>{escape(shown)}</PublisherDisplayName>
    <Logo>Assets\\StoreLogo.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.22000.0" MaxVersionTested="10.0.26100.0" />
  </Dependencies>
  <Resources>
    <Resource Language="ja-JP" />
  </Resources>
  <Applications>
    <Application Id="SheetForge" Executable="SheetForge.exe" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName="{NAME}" Description="Excelの表の中身を架空のデータに入れ替えます。" BackgroundColor="transparent"
        Square150x150Logo="Assets\\Square150x150Logo.png" Square44x44Logo="Assets\\Square44x44Logo.png" />
    </Application>
  </Applications>
  <Capabilities>
    <rescap:Capability Name="runFullTrust" />
  </Capabilities>
</Package>
"""


def layout(app, out, name, publisher, shown):
    if not (app / "SheetForge.exe").is_file():
        raise SystemExit("Built app not found")
    text = manifest(name, publisher, shown)
    shutil.copytree(app, out)  # Refuses an existing folder.
    (out / "Assets").mkdir()
    for file, size in LOGOS.items():
        (out / "Assets" / file).write_bytes(png(size))
    (out / "AppxManifest.xml").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("app", type=Path)
    parser.add_argument("out", type=Path)
    for option in ("--name", "--publisher", "--display-publisher"):
        parser.add_argument(option, required=True)
    args = parser.parse_args()
    layout(args.app, args.out, args.name, args.publisher, args.display_publisher)
