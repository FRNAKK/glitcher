# PyInstaller spec for the single-file Glitcher.exe (windowed) kept in the repo root.
# Run from the repo root:
#   python -m PyInstaller --noconfirm --clean packaging\windows\Glitcher_onefile.spec
# Output: dist\Glitcher.exe
import os
import re
from PyInstaller.utils.hooks import collect_all, collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
ICON = os.path.join(ROOT, "build", "glitcher.ico")

# Version shown in the exe's Properties > Details, read from glitcher/__init__.py.
with open(os.path.join(ROOT, "glitcher", "__init__.py"), encoding="utf-8") as fh:
    VERSION = re.search(r'^__version__ = "([^"]+)"', fh.read(), re.MULTILINE).group(1)
_nums = tuple(int(n) for n in re.findall(r"\d+", VERSION))[:4]
_nums = _nums + (0,) * (4 - len(_nums))
VERSION_INFO = VSVersionInfo(
    ffi=FixedFileInfo(filevers=_nums, prodvers=_nums),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "Glitcher"),
            StringStruct("ProductName", "Glitcher"),
            StringStruct("FileVersion", VERSION),
            StringStruct("ProductVersion", VERSION),
            StringStruct("OriginalFilename", "Glitcher.exe"),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

datas = [(os.path.join(ROOT, "ui", "assets"), os.path.join("ui", "assets"))]
binaries = []
hiddenimports = collect_submodules("glitcher") + collect_submodules("ui")

heif_datas, heif_bins, heif_hidden = collect_all("pillow_heif")
datas += heif_datas
binaries += heif_bins
hiddenimports += heif_hidden

a = Analysis(
    [os.path.join(SPECPATH, "glitcher_launcher.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Glitcher",
    console=False,
    icon=ICON if os.path.exists(ICON) else None,
    upx=False,
    version=VERSION_INFO,
)
