"""Build, verify, smoke-test, and package slim TranslateKing v1.0.0 for Windows x64."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = ROOT / "dist" / "TranslateKing"
OUT_DIR = ROOT / "packaging" / "out"
ISCC_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno" / "ISCC.exe"


def _ensure_pyinstaller() -> None:
    if importlib.util.find_spec("PyInstaller") is None:
        print("[build] Installing build-time PyInstaller into .venv...")
        subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"], check=True)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _zip_portable(src_dir: Path, zip_path: Path) -> None:
    print(f"[build] Creating portable ZIP: {zip_path.name} ...")
    if zip_path.exists():
        zip_path.unlink()
    portable_note = (
        "TranslateKing Portable Mode\n"
        "Keeping this file next to TranslateKing.exe stores settings and downloaded\n"
        "offline language packs inside ./data and ./models beside the app.\n"
    )
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(src_dir.rglob("*")):
            if file_path.is_file():
                arc = Path("TranslateKing") / file_path.relative_to(src_dir)
                zf.write(file_path, arc.as_posix())
        zf.writestr("TranslateKing/portable.txt", portable_note)
    print(f"[build] Portable ZIP size: {zip_path.stat().st_size / (1024 * 1024):.1f} MB")


def main() -> None:
    _ensure_pyinstaller()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Ensure icons exist before bundling
    sys.path.insert(0, str(ROOT / "src"))
    from app_icon import generate_icons

    generate_icons(str(ROOT / "src" / "assets"))

    print("[build] Running PyInstaller (slim, CPU-only, zero NVIDIA DLLs)...")
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", str(ROOT / "packaging" / "translateking.spec")],
        cwd=str(ROOT),
        check=True,
    )

    for doc in ("LICENSE", "THIRD_PARTY_NOTICES.md", "README.md"):
        shutil.copy2(ROOT / doc, DIST_DIR / doc)
    shutil.copy2(ROOT / "packaging" / "LICENSE.LGPLv3", DIST_DIR / "LICENSE.LGPLv3")

    print("[build] Verifying bundle cleanliness...")
    subprocess.run(
        [sys.executable, str(ROOT / "packaging" / "verify_bundle_clean.py"), str(DIST_DIR)],
        cwd=str(ROOT),
        check=True,
    )

    exe_path = DIST_DIR / "TranslateKing.exe"
    print("[build] Smoke-testing TranslateKing.exe --self-test ...")
    res = subprocess.run([str(exe_path), "--self-test"], cwd=str(DIST_DIR), capture_output=True, text=True, timeout=60)
    print(res.stdout.strip())
    if res.returncode != 0 or "TRANSLATEKING_SELF_TEST_OK" not in res.stdout:
        print(res.stderr, file=sys.stderr)
        raise RuntimeError(f"Self-test failed with code {res.returncode}")

    # Build Inno Setup installer
    if not ISCC_EXE.is_file():
        raise FileNotFoundError(f"Inno Setup compiler not found at {ISCC_EXE}")
    print("[build] Compiling Inno Setup installer...")
    subprocess.run([str(ISCC_EXE), str(ROOT / "packaging" / "translateking_setup.iss")], cwd=str(ROOT / "packaging"), check=True)
    setup_exe = OUT_DIR / f"TranslateKing-Setup-v{VERSION}-win64.exe"
    print(f"[build] Installer size: {setup_exe.stat().st_size / (1024 * 1024):.1f} MB")

    # Build portable ZIP
    portable_zip = OUT_DIR / f"TranslateKing-v{VERSION}-win64-portable.zip"
    _zip_portable(DIST_DIR, portable_zip)

    # Checksums
    sums_path = OUT_DIR / "SHA256SUMS.txt"
    lines = []
    for artifact in (setup_exe, portable_zip):
        lines.append(f"{_sha256_file(artifact)}  {artifact.name}")
    sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("[build] Wrote SHA256SUMS.txt:")
    print("\n".join(lines))
    print("[build] WINDOWS RELEASE BUILD COMPLETE")


if __name__ == "__main__":
    main()
