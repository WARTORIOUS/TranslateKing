"""Verify a built TranslateKing bundle is clean, legal, and free of NVIDIA binaries."""

from __future__ import annotations

import re
import sys
from pathlib import Path

_NVIDIA_FORBIDDEN = re.compile(
    r"^(cublas|cudnn|nvrtc|nvcuda|nvblas|cudart|libcublas|libcudnn|libnvrtc|libcudart).*\.(dll|so(\..*)?|dylib)$",
    re.IGNORECASE,
)

_FORBIDDEN_TEXT = [
    re.compile(r"david@dwbeck\.com", re.IGNORECASE),
    re.compile(r"yahoo\.com", re.IGNORECASE),
    re.compile(r"c:\\users\\warto", re.IGNORECASE),
    re.compile(r"g:\\antigravity", re.IGNORECASE),
]

_REQUIRED_DOCS = ("LICENSE", "LICENSE.LGPLv3", "THIRD_PARTY_NOTICES.md")


def verify_bundle(target: Path) -> None:
    if not target.is_dir():
        raise FileNotFoundError(f"Bundle directory not found: {target}")

    nvidia_hits: list[str] = []
    privacy_hits: list[str] = []

    for path in target.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(target).as_posix()
        name = path.name
        is_bin = any(name.lower().endswith(ext) or ".so." in name.lower() for ext in (".dll", ".so", ".dylib", ".pyd"))
        if is_bin and (_NVIDIA_FORBIDDEN.match(name) or "/nvidia/" in f"/{rel.lower()}"):
            nvidia_hits.append(rel)

        if path.suffix.lower() in (".md", ".txt", ".json") and path.stat().st_size < 2_000_000:
            # Check our own top-level notices/docs only (skip third-party metadata)
            if "/" not in rel or rel.startswith("Contents/Resources/"):
                text = path.read_text(encoding="utf-8", errors="ignore")
                for rx in _FORBIDDEN_TEXT:
                    if rx.search(text):
                        privacy_hits.append(f"{rel}: {rx.pattern}")

    # Require licence notices either at bundle root or inside macOS .app Contents/Resources
    doc_root = target / "Contents" / "Resources" if target.name.endswith(".app") else target
    missing_docs = [doc for doc in _REQUIRED_DOCS if not (doc_root / doc).is_file()]

    errors: list[str] = []
    if nvidia_hits:
        errors.append(f"Forbidden NVIDIA binaries found ({len(nvidia_hits)}): {nvidia_hits[:10]}")
    if missing_docs:
        errors.append(f"Missing required legal docs in {doc_root}: {missing_docs}")
    if privacy_hits:
        errors.append(f"Privacy scan hits: {privacy_hits}")

    if errors:
        for e in errors:
            print(f"[verify] FAIL: {e}", file=sys.stderr)
        sys.exit(1)

    total_mb = sum(p.stat().st_size for p in target.rglob("*") if p.is_file()) / (1024 * 1024)
    print(f"[verify] OK: {target.name} ({total_mb:.1f} MB) | 0 NVIDIA binaries | docs present | privacy clean")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python packaging/verify_bundle_clean.py <dist_dir>", file=sys.stderr)
        sys.exit(2)
    verify_bundle(Path(sys.argv[1]).resolve())
