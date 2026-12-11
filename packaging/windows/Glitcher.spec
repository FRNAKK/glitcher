# PyInstaller spec for Glitcher.exe (one-folder, windowed). Run from the repo root:
#   python -m PyInstaller --noconfirm --clean packaging\windows\Glitcher.spec
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
ICON = os.path.join(ROOT, "build", "glitcher.ico")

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
    [],
    exclude_binaries=True,
    name="Glitcher",
    console=False,
    icon=ICON if os.path.exists(ICON) else None,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Glitcher", upx=False)
