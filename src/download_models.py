"""Download and extract official Argos OpenNMT offline language packs.

Only extracts metadata.json, tokenizer files (sentencepiece.model / vocab), and
the CTranslate2 model/ directory (skipping stanza/ to save hundreds of megabytes).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from typing import Callable

ARGOS_INDEX_URL = "https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json"
# Tested overrides where a newer Argos index build is incompatible with CTranslate2 4.x
MODEL_URL_OVERRIDES: dict[tuple[str, str], str] = {
    ("es", "en"): "https://argos-net.com/v1/translate-es_en-1_0.argosmodel",
}
DEFAULT_PAIRS = [
    ("fr", "en"),
    ("en", "fr"),
    ("es", "en"),
    ("en", "es"),
    ("de", "en"),
    ("en", "de"),
    ("it", "en"),
    ("en", "it"),
    ("pt", "en"),
    ("en", "pt"),
    ("zh", "en"),
    ("en", "zh"),
]

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MODELS_DIR = os.path.join(_BASE_DIR, "models", "argos")


def fetch_argos_index(timeout: int = 20) -> list[dict]:
    req = urllib.request.Request(ARGOS_INDEX_URL, headers={"User-Agent": "TranslateKing/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_available_english_languages(index: list[dict] | None = None) -> list[dict]:
    """Return languages that have BOTH <lang>->en and en-><lang> packs."""
    data = index if index is not None else fetch_argos_index()
    to_en: dict[str, dict] = {}
    from_en: dict[str, dict] = {}
    for entry in data:
        fc = entry.get("from_code")
        tc = entry.get("to_code")
        if tc == "en" and fc and fc != "en":
            to_en[fc] = entry
        elif fc == "en" and tc and tc != "en":
            from_en[tc] = entry

    common = sorted(set(to_en.keys()) & set(from_en.keys()))
    result = []
    for code in common:
        name = to_en[code].get("from_name") or from_en[code].get("to_name") or code.upper()
        result.append(
            {
                "code": code,
                "name": name,
                "to_en": to_en[code],
                "from_en": from_en[code],
            }
        )
    result.sort(key=lambda item: item["name"].lower())
    return result


def _extract_essential_files(zip_path: str, target_dir: str) -> dict:
    """Extract metadata.json, sentencepiece.model, and model/* into target_dir."""
    parent = os.path.dirname(target_dir)
    os.makedirs(parent, exist_ok=True)
    tmp_dir = tempfile.mkdtemp(prefix=".argos_tmp_", dir=parent)
    try:
        has_sp = False
        has_bpe = False
        extracted = []
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            for member in names:
                parts = member.replace("\\", "/").split("/")
                if len(parts) < 2 or member.endswith("/"):
                    continue
                # Strip leading package folder name
                rel_parts = parts[1:]
                rel = "/".join(rel_parts)
                # Keep metadata, tokenizer files, and CTranslate2 model files; skip stanza/
                if rel_parts[0] == "stanza":
                    continue
                if rel_parts[0] in ("model", "sentencepiece.model", "bpe.model", "metadata.json", "README.md", "bpe.codes", "source.spm", "target.spm"):
                    # Prevent path traversal
                    if ".." in rel_parts:
                        continue
                    out_path = os.path.join(tmp_dir, *rel_parts)
                    os.makedirs(os.path.dirname(out_path), exist_ok=True)
                    with zf.open(member) as src, open(out_path, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    extracted.append(rel)
                    if rel.endswith(".model") or rel.endswith(".spm"):
                        has_sp = True
                    if rel == "bpe.codes":
                        has_bpe = True

        meta_path = os.path.join(tmp_dir, "metadata.json")
        metadata = {}
        if os.path.isfile(meta_path):
            with open(meta_path, "r", encoding="utf-8") as fp:
                metadata = json.load(fp)

        model_bin = os.path.join(tmp_dir, "model", "model.bin")
        if not os.path.isfile(model_bin):
            raise RuntimeError("Archive is missing model/model.bin")

        if not has_sp and has_bpe:
            raise RuntimeError("Archive uses bpe.codes instead of sentencepiece.model")
        if not has_sp:
            raise RuntimeError("Archive is missing sentencepiece.model")

        # Atomic swap
        if os.path.exists(target_dir):
            backup = target_dir + ".old_bak"
            if os.path.exists(backup):
                shutil.rmtree(backup, ignore_errors=True)
            os.replace(target_dir, backup)
            os.replace(tmp_dir, target_dir)
            shutil.rmtree(backup, ignore_errors=True)
        else:
            os.replace(tmp_dir, target_dir)

        return {"metadata": metadata, "files": extracted, "has_sp": has_sp, "has_bpe": has_bpe}
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise


def download_and_install_pair(
    from_code: str,
    to_code: str,
    models_dir: str = DEFAULT_MODELS_DIR,
    index: list[dict] | None = None,
    progress_cb: Callable[[str, float], None] | None = None,
) -> str:
    """Download a single directional Argos model into models_dir/<from>_<to>/."""
    url = MODEL_URL_OVERRIDES.get((from_code, to_code))
    if not url:
        data = index if index is not None else fetch_argos_index()
        matches = [x for x in data if x.get("from_code") == from_code and x.get("to_code") == to_code]
        if not matches:
            raise ValueError(f"No Argos package found for {from_code} -> {to_code}")

        entry = matches[0]
        links = entry.get("links") or []
        if not links:
            raise ValueError(f"No download links for {from_code} -> {to_code}")

        url = links[0]
    target_dir = os.path.join(models_dir, f"{from_code}_{to_code}")
    os.makedirs(models_dir, exist_ok=True)

    fd_num, tmp_zip = tempfile.mkstemp(prefix=f".dl_{from_code}_{to_code}_", suffix=".zip", dir=models_dir)
    os.close(fd_num)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "TranslateKing/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            read_bytes = 0
            with open(tmp_zip, "wb") as fp:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    fp.write(chunk)
                    read_bytes += len(chunk)
                    if progress_cb and total > 0:
                        progress_cb(
                            f"Downloading {from_code}→{to_code} ({read_bytes / (1024*1024):.1f} / {total / (1024*1024):.1f} MB)",
                            min(0.92, read_bytes / total * 0.92),
                        )

        if progress_cb:
            progress_cb(f"Extracting {from_code}→{to_code}...", 0.95)
        info = _extract_essential_files(tmp_zip, target_dir)
        if progress_cb:
            progress_cb(f"Installed {from_code}→{to_code} (v{info['metadata'].get('package_version', '?')})", 1.0)
        return target_dir
    finally:
        if os.path.exists(tmp_zip):
            try:
                os.remove(tmp_zip)
            except OSError:
                pass


def ensure_default_models(models_dir: str = DEFAULT_MODELS_DIR) -> None:
    os.makedirs(models_dir, exist_ok=True)
    needed = [
        pair
        for pair in DEFAULT_PAIRS
        if not os.path.isfile(os.path.join(models_dir, f"{pair[0]}_{pair[1]}", "model", "model.bin"))
    ]
    if not needed:
        print("All default offline language models are already installed.")
        return

    print(f"Fetching Argos package index for {len(needed)} models...")
    index = fetch_argos_index()
    for fc, tc in needed:
        print(f"Installing {fc} -> {tc}...")
        target = download_and_install_pair(
            fc,
            tc,
            models_dir=models_dir,
            index=index,
            progress_cb=lambda msg, frac: None,
        )
        print(f"  OK: {target}")
    print("Done!")


if __name__ == "__main__":
    target_dir = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODELS_DIR
    ensure_default_models(target_dir)
