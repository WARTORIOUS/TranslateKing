# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform slim PyInstaller spec for TranslateKing (Windows / Linux / macOS).

Bundles:
- Python runtime + Tkinter + TranslateKing source + icons
- RapidOCR PP-OCRv6 multilingual ONNX models (Apache-2.0, ~30 MB) so offline OCR works immediately
- Lingua language detection (75 languages) + CTranslate2 CPU + SentencePiece

Deliberately excludes:
- Argos translation packs (downloaded on demand by the user in 1 click)
- EVERY proprietary NVIDIA binary (e.g. ctranslate2/cudnn64_9.dll)
- Test / dev tools (pytest, torch, tensorflow, playwright)
"""

import re
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

_NVIDIA_FORBIDDEN = re.compile(
    r"^(cublas|cudnn|nvrtc|nvcuda|nvblas|cudart|libcublas|libcudnn|libnvrtc|libcudart).*\.(dll|so(\..*)?|dylib)$",
    re.IGNORECASE,
)

# Keep slim: strip the unused PP-OCRv5 Latin rec model (PP-OCRv6 multilingual handles Latin + CJK)
_SKIP_ONNX = {"latin_PP-OCRv5_rec_mobile.onnx"}


def _is_forbidden_nvidia(dest: str, src: str = "") -> bool:
    for p in (dest, src):
        norm = str(p).replace("\\", "/").lower()
        name = norm.rsplit("/", 1)[-1]
        is_bin = any(name.endswith(ext) or ".so." in name for ext in (".dll", ".so", ".dylib", ".pyd"))
        if "/nvidia/" in f"/{norm}" and is_bin:
            return True
        if _NVIDIA_FORBIDDEN.match(name):
            return True
    return False


def _filter_entries(entries):
    out = []
    removed = []
    for entry in entries:
        dest, src = entry[0], entry[1]
        name = str(dest).replace("\\", "/").rsplit("/", 1)[-1]
        if _is_forbidden_nvidia(dest, src):
            removed.append(dest)
            continue
        if name in _SKIP_ONNX:
            removed.append(dest)
            continue
        out.append(entry)
    if removed:
        print(f"[translateking.spec] Stripped {len(removed)} entries: {removed[:10]}")
    return out


datas = [
    (str(ROOT / "src" / "assets"), "assets"),
]
datas += collect_data_files("rapidocr", include_py_files=False)
datas += collect_data_files("lingua", include_py_files=False)
datas += collect_data_files("sacremoses", include_py_files=False)

# Strip NVIDIA data files & unused optional ONNX models
datas = [
    d for d in datas
    if not _is_forbidden_nvidia(d[1], d[0])
    and Path(d[0]).name not in _SKIP_ONNX
]

hiddenimports = [
    "app_icon",
    "download_models",
    "i18n",
    "ocr_engine",
    "ollama_engine",
    "screen_capture",
    "translator_engine",
    "ctranslate2",
    "sentencepiece",
    "onnxruntime",
    "rapidocr",
    "lingua",
    "mss",
    "pynput",
    "sacremoses",
    "subword_nmt",
    "PIL",
    "PIL.Image",
    "PIL.ImageTk",
    "PIL.ImageEnhance",
    "PIL.ImageOps",
    "PIL.ImageDraw",
    "tkinter",
    "tkinter.ttk",
    "tkinter.messagebox",
]

hiddenimports += collect_submodules("rapidocr")
hiddenimports += collect_submodules("mss")
hiddenimports += collect_submodules("pynput")

if IS_WIN:
    hiddenimports += ["pynput.keyboard._win32", "pynput.mouse._win32", "mss.windows"]
elif IS_MAC:
    hiddenimports += ["pynput.keyboard._darwin", "pynput.mouse._darwin", "mss.darwin"]
else:
    hiddenimports += ["pynput.keyboard._xorg", "pynput.mouse._xorg", "mss.linux"]

a = Analysis(
    [str(ROOT / "src" / "translateking.pyw")],
    pathex=[str(ROOT), str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "_pytest",
        "playwright",
        "nvidia",
        "nvidia.cublas",
        "nvidia.cudnn",
        "nvidia.cuda_nvrtc",
        "torch",
        "tensorflow",
        "matplotlib",
        "scipy",
    ],
    noarchive=False,
)

# Hard filter: strip EVERY NVIDIA DLL/SO/dylib (including ctranslate2/cudnn64_9.dll!)
a.binaries = _filter_entries(a.binaries)
a.datas = _filter_entries(a.datas)

pyz = PYZ(a.pure, a.zipped_data)

icon_path = str(ROOT / "src" / "assets" / "translateking.ico") if IS_WIN else None

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TranslateKing",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False if (IS_WIN or IS_MAC) else True,
    icon=icon_path,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="TranslateKing",
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="TranslateKing.app",
        icon=None,
        bundle_identifier="com.dwbeck.translateking",
        info_plist={
            "CFBundleName": "TranslateKing",
            "CFBundleDisplayName": "TranslateKing",
            "CFBundleVersion": "1.0.0",
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
            "NSScreenCaptureUsageDescription": "TranslateKing captures a selected screen region to read and translate text offline.",
        },
    )
