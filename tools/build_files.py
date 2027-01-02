"""Files the installer build needs: version numbers, icon and third-party notices.

python tools/build_files.py env       print NAME=value lines for the CI environment
python tools/build_files.py icon OUT
python tools/build_files.py details OUT NAME  version resource for one executable (PyInstaller --version-file)
python tools/build_files.py notices OUT
python tools/build_files.py trim DIR  remove Tcl's time zone files from a built app folder
"""
import importlib.metadata as metadata
import shutil
import sys
import tkinter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sheet_forge.icon import ico
from sheet_forge.version import CHANNEL, NAME, VERSION

SHIPPED = ("openpyxl", "et-xmlfile", "defusedxml", "pyinstaller")


def rank(version):
    major, minor, build = map(int, version.split("."))
    return major * 10000 + minor * 100 + build


def next_version():
    """Only for the synthetic upgrade fixture."""
    major, minor, build = map(int, VERSION.split("."))
    if build >= 98:
        raise SystemExit("No room for an upgrade fixture")
    return f"{major}.{minor}.{build + 1}"


def details(name, version=VERSION):
    """What Windows shows under Properties > Details, and what a signed file is recognised by."""
    numbers = tuple(map(int, version.split("."))) + (0,)
    texts = {"CompanyName": NAME, "FileDescription": NAME, "FileVersion": version, "InternalName": name,
             "OriginalFilename": name + ".exe", "ProductName": NAME, "ProductVersion": version}
    rows = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in texts.items())
    return (f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)), "
            f"kids=[StringFileInfo([StringTable('041104B0', [{rows}])]), VarFileInfo([VarStruct('Translation', [0x0411, 1200])])])\n")


def notices():
    parts = [f"{NAME} contains the following third-party software.\n"]
    base = Path(sys.base_prefix)
    python = next((p for p in (base / "LICENSE.txt", base / "LICENSE") if p.is_file()), None)
    if python is None:
        raise SystemExit("Python license text not found")
    parts.append(f"===== Python {sys.version.split()[0]} and bundled libraries =====\n\n" + python.read_text(encoding="utf-8", errors="replace"))
    tcl = [p for p in (Path(tkinter.Tcl().eval("info library")) / "license.terms", *base.glob("tcl/t*8*/license.terms")) if p.is_file()]
    for path in sorted(set(p.resolve() for p in tcl)):
        parts.append(f"===== {path.parent.name} (Tcl/Tk) =====\n\n" + path.read_text(encoding="utf-8", errors="replace"))
    for name in SHIPPED:
        dist = metadata.distribution(name)
        files = [f for f in dist.files or () if ".dist-info" in str(f) and any(w in f.name.upper() for w in ("LICENSE", "LICENCE", "COPYING"))]
        texts = [Path(f.locate()).read_text(encoding="utf-8", errors="replace") for f in files]
        if not texts:
            raise SystemExit(f"License text not found: {name}")
        parts.append(f"===== {name} {dist.version} =====\n\n" + "\n\n".join(texts))
    return "\n\n".join(parts)


def trim(folder):
    """The app never asks Tcl for a time zone. 600 small files only slow down installing and the first start."""
    zones = Path(folder) / "_internal" / "_tcl_data" / "tzdata"
    if not zones.is_dir():
        raise SystemExit("Time zone files not found")
    shutil.rmtree(zones)


if __name__ == "__main__":
    if sys.argv[1:] == ["env"]:
        print(f"SF_VERSION={VERSION}\nSF_CHANNEL={CHANNEL}\nSF_NAME={NAME}\nSF_RANK={rank(VERSION)}\nSF_NEXT={next_version()}\nSF_NEXT_RANK={rank(next_version())}")
    elif len(sys.argv) == 3 and sys.argv[1] == "icon":
        Path(sys.argv[2]).write_bytes(ico())
    elif len(sys.argv) == 4 and sys.argv[1] == "details":
        Path(sys.argv[2]).write_text(details(sys.argv[3]), encoding="utf-8")
    elif len(sys.argv) == 3 and sys.argv[1] == "notices":
        Path(sys.argv[2]).write_text(notices(), encoding="utf-8")
    elif len(sys.argv) == 3 and sys.argv[1] == "trim":
        trim(sys.argv[2])
    else:
        raise SystemExit(__doc__)
