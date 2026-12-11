"""Fuse the Apple Silicon and Intel Glitcher.app into one app for every Mac.

Usage (macOS, needs lipo): python fuse_apps.py ARM.app INTEL.app OUT.app

Files equal in both builds are kept once; Mach-O binaries that differ are
merged with lipo; files present in one build only are copied. The two
PyInstaller launchers stay separate (Contents/MacOS/Glitcher-arm64 and
Glitcher-x86_64, each carries its own Python archive) and Contents/MacOS/Glitcher
is a tiny universal launcher (launcher.c) that starts the right one for the
Mac's chip. The old code signature is dropped: sign the result again.
"""

from __future__ import annotations

import filecmp
import os
import shutil
import subprocess
import sys
from pathlib import Path

LAUNCHER_C = Path(__file__).with_name("launcher.c")

MACHO = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa\xcf"}


def is_macho(path: Path) -> bool:
    with path.open("rb") as fh:
        return fh.read(4) in MACHO


def archs(path: Path) -> set[str]:
    out = subprocess.run(["lipo", "-archs", str(path)], capture_output=True, text=True, check=True)
    return set(out.stdout.split())


def walk(root: Path) -> dict[str, Path]:
    found = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            found[str(p.relative_to(root))] = p
    return found


def main() -> int:
    arm, intel, out = (Path(p) for p in sys.argv[1:4])
    if out.exists():
        shutil.rmtree(out)
    a, b = walk(arm), walk(intel)
    main_exe = os.path.join("Contents", "MacOS", "Glitcher")
    merged = kept_arm = 0
    for rel in sorted(set(a) | set(b)):
        if rel == main_exe or rel.startswith(os.path.join("Contents", "_CodeSignature")):
            continue
        src_a, src_b = a.get(rel), b.get(rel)
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        src = src_a or src_b
        if src.is_symlink():
            # Links to the Qt pieces dropped by the spec point nowhere: skip
            # them, a dangling link fails the code signature check.
            if not src.exists():
                print(f"dangling link dropped: {rel}")
                continue
            if not dst.is_symlink() and not dst.exists():
                os.symlink(os.readlink(src), dst)
            continue
        if src.is_dir():
            dst.mkdir(exist_ok=True)
            continue
        if src_a is None or src_b is None or src_b.is_symlink() or src_b.is_dir():
            shutil.copy2(src, dst)
            continue
        if filecmp.cmp(src_a, src_b, shallow=False):
            shutil.copy2(src_a, dst)
            continue
        if is_macho(src_a) and is_macho(src_b):
            arch_a, arch_b = archs(src_a), archs(src_b)
            if arch_a.isdisjoint(arch_b):
                subprocess.run(["lipo", "-create", str(src_a), str(src_b), "-output", str(dst)], check=True)
                os.chmod(dst, os.stat(src_a).st_mode)
                merged += 1
                continue
            shutil.copy2(src_a if arch_a >= arch_b else src_b, dst)
            continue
        # Text/data that differs between the builds (e.g. a package's build
        # config): the Apple Silicon copy wins.
        print(f"differs, kept arm64: {rel}")
        shutil.copy2(src_a, dst)
        kept_arm += 1
    macos = out / "Contents" / "MacOS"
    macos.mkdir(parents=True, exist_ok=True)
    shutil.copy2(arm / main_exe, macos / "Glitcher-arm64")
    shutil.copy2(intel / main_exe, macos / "Glitcher-x86_64")
    subprocess.run(
        ["clang", "-O2", "-arch", "arm64", "-arch", "x86_64", "-mmacosx-version-min=11.0",
         "-o", str(macos / "Glitcher"), str(LAUNCHER_C)],
        check=True,
    )
    print(f"fused into {out}: {merged} binaries merged with lipo, {kept_arm} differing data files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
