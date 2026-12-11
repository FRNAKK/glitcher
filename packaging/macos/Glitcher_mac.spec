# PyInstaller spec for the macOS Glitcher.app (built by .github/workflows/macos.yml).
# Run from the repo root, on a Mac:
#   python packaging/macos/make_iconset.py build/glitcher.iconset
#   iconutil -c icns build/glitcher.iconset -o build/glitcher.icns
#   python -m PyInstaller --noconfirm --clean packaging/macos/Glitcher_mac.spec
# Output: dist/Glitcher.app (one-folder bundle: starts faster than a one-file app).
import os
import re
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
ICON = os.path.join(ROOT, "build", "glitcher.icns")

with open(os.path.join(ROOT, "glitcher", "__init__.py"), encoding="utf-8") as fh:
    VERSION = re.search(r'^__version__ = "([^"]+)"', fh.read(), re.MULTILINE).group(1)

datas = [(os.path.join(ROOT, "ui", "assets"), os.path.join("ui", "assets"))]
binaries = []
hiddenimports = collect_submodules("glitcher") + collect_submodules("ui")

heif_datas, heif_bins, heif_hidden = collect_all("pillow_heif")
datas += heif_datas
binaries += heif_bins
hiddenimports += heif_hidden

a = Analysis(
    # Same launcher as Windows: it only guards against a missing stdout/stderr.
    [os.path.join(ROOT, "packaging", "windows", "glitcher_launcher.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest"],
    noarchive=False,
)
# Qt pieces Glitcher never uses, pulled in only by plugins (PDF image format,
# virtual keyboard -> Qt Quick/QML): about 20 MB per architecture. Dropping them
# keeps the universal .dmg under GitHub's 100 MB file limit.
_UNUSED = ("QtPdf", "QtQuick", "QtQml", "QtVirtualKeyboard",
           "libqpdf", "libqtvirtualkeyboardplugin", "libqtuiotouchplugin")
a.binaries = [b for b in a.binaries if not any(u in b[0] or u in b[1] for u in _UNUSED)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Glitcher",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Glitcher", upx=False)

app = BUNDLE(
    coll,
    name="Glitcher.app",
    icon=ICON if os.path.exists(ICON) else None,
    bundle_identifier="io.github.frnakk.glitcher",
    version=VERSION,
    info_plist={
        "CFBundleName": "Glitcher",
        "CFBundleDisplayName": "Glitcher",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,
        "LSApplicationCategoryType": "public.app-category.graphics-design",
        "NSHumanReadableCopyright": "Gabriele Franchino and Paolo Cante",
    },
)
