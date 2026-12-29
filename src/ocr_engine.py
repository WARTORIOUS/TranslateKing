"""Offline OCR engine powered by RapidOCR + ONNXRuntime, tuned for games and screens.

Uses PaddleOCR Latin recognition by default so accented European characters
(French, Spanish, German, Italian, Portuguese) are preserved cleanly.
"""

from __future__ import annotations

import threading
from typing import Any

import numpy as np
from PIL import Image, ImageOps

SCRIPT_OPTIONS = {
    "auto": "All Languages (Chinese, Japanese, Korean, Cyrillic & Latin)",
    "latin": "Latin (French, Spanish, German, Italian, etc.)",
    "ch": "Chinese / English",
    "japan": "Japanese",
    "korean": "Korean",
    "cyrillic": "Cyrillic (Russian, Ukrainian, etc.)",
}


def _edge_median_color(rgb_arr: np.ndarray) -> tuple[int, int, int]:
    """Sample border pixels to pad game captures cleanly without harsh contrast edges."""
    h, w, _ = rgb_arr.shape
    if h == 0 or w == 0:
        return (255, 255, 255)
    top = rgb_arr[0, :, :]
    bottom = rgb_arr[h - 1, :, :]
    left = rgb_arr[:, 0, :]
    right = rgb_arr[:, w - 1, :]
    border = np.concatenate([top, bottom, left, right], axis=0)
    med = np.median(border, axis=0)
    return (int(med[0]), int(med[1]), int(med[2]))


def preprocess_for_ocr(pil_img: Image.Image) -> list[tuple[str, np.ndarray]]:
    """Prepare one or two OCR-ready BGR/RGB numpy variants tuned for game text.

    Small captures are upscaled with Lanczos and padded with their edge median
    colour. Dark HUD backgrounds (mean luminance < 115) also emit an inverted
    high-contrast variant so we can pick the higher-confidence result.
    """
    rgb = pil_img.convert("RGB")
    w, h = rgb.size

    # Upscale tiny subtitles or game chat boxes so recognition stays sharp
    scale = 1.0
    if h < 90 or w < 220:
        scale = 3.0
    elif h < 160 or w < 380:
        scale = 2.0

    if scale > 1.0:
        # Cap maximum upscaled dimension to stay fast
        max_dim = 2200
        if max(w * scale, h * scale) > max_dim:
            scale = max(1.0, max_dim / max(w, h))
        rgb = rgb.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.LANCZOS)

    arr = np.array(rgb)
    bg_color = _edge_median_color(arr)
    pad = 18
    padded = ImageOps.expand(rgb, border=pad, fill=bg_color)
    padded_arr = np.array(padded)

    # Convert RGB -> BGR for OpenCV/RapidOCR convention
    variants: list[tuple[str, np.ndarray]] = [("original", padded_arr[:, :, ::-1].copy())]

    # Estimate luminance on the original region
    luma = float(np.mean(0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]))
    if luma < 115.0:
        gray = ImageOps.grayscale(padded)
        inverted = ImageOps.invert(gray)
        stretched = ImageOps.autocontrast(inverted, cutoff=1)
        inv_rgb = stretched.convert("RGB")
        inv_arr = np.array(inv_rgb)
        variants.append(("inverted_hud", inv_arr[:, :, ::-1].copy()))

    return variants


def _group_lines(boxes: list[Any], txts: list[str], scores: list[float]) -> tuple[str, float]:
    """Sort OCR boxes into natural top-to-bottom, left-to-right reading order."""
    items = []
    for box, txt, score in zip(boxes, txts, scores):
        text = (txt or "").strip()
        if not text:
            continue
        pts = np.asarray(box, dtype=float)
        xs = pts[:, 0]
        ys = pts[:, 1]
        y_top = float(np.min(ys))
        y_bot = float(np.max(ys))
        y_mid = (y_top + y_bot) * 0.5
        height = max(1.0, y_bot - y_top)
        x_left = float(np.min(xs))
        items.append((y_mid, height, x_left, text, float(score)))

    if not items:
        return ("", 0.0)

    items.sort(key=lambda r: (r[0], r[2]))

    lines: list[list[tuple[float, float, float, str, float]]] = []
    for item in items:
        y_mid, height, x_left, text, score = item
        placed = False
        for line in lines:
            avg_mid = sum(r[0] for r in line) / len(line)
            avg_h = sum(r[1] for r in line) / len(line)
            if abs(y_mid - avg_mid) <= max(avg_h, height) * 0.55:
                line.append(item)
                placed = True
                break
        if not placed:
            lines.append([item])

    out_lines = []
    all_scores = []
    for line in lines:
        line.sort(key=lambda r: r[2])
        out_lines.append(" ".join(r[3] for r in line))
        all_scores.extend(r[4] for r in line)

    avg_conf = sum(all_scores) / len(all_scores) if all_scores else 0.0
    return ("\n".join(out_lines).strip(), avg_conf)


class OfflineOCR:
    """Lazy, thread-safe RapidOCR wrapper supporting Latin, CJK, and Cyrillic."""

    def __init__(self, script: str = "auto") -> None:
        self._lock = threading.Lock()
        self._script = script if script in SCRIPT_OPTIONS else "auto"
        self._engine = None

    @property
    def script(self) -> str:
        return self._script

    def set_script(self, script: str) -> None:
        new_script = script if script in SCRIPT_OPTIONS else "auto"
        with self._lock:
            if new_script != self._script:
                self._script = new_script
                self._engine = None

    def _get_engine(self):
        with self._lock:
            if self._engine is not None:
                return self._engine

            from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

            if self._script == "auto":
                # All-in-one PP-OCRv6 Multilingual: Chinese, Japanese, Korean, Cyrillic & accented Latin
                attempts = [
                    {
                        "Det.ocr_version": OCRVersion.PPOCRV6,
                        "Det.model_type": ModelType.SMALL,
                        "Rec.ocr_version": OCRVersion.PPOCRV6,
                        "Rec.model_type": ModelType.SMALL,
                        "Rec.lang_type": LangRec.CH,
                    },
                    {
                        "Rec.lang_type": LangRec.LATIN,
                        "Rec.ocr_version": OCRVersion.PPOCRV5,
                        "Rec.model_type": ModelType.MOBILE,
                    },
                ]
            else:
                lang_map = {
                    "latin": LangRec.LATIN,
                    "ch": LangRec.CH,
                    "japan": LangRec.JAPAN,
                    "korean": LangRec.KOREAN,
                    "cyrillic": LangRec.CYRILLIC,
                }
                lang_enum = lang_map.get(self._script, LangRec.LATIN)

                # Use PP-OCRv5 Mobile first, then fall back gracefully
                attempts = [
                    {
                        "Rec.lang_type": lang_enum,
                        "Rec.ocr_version": OCRVersion.PPOCRV5,
                        "Rec.model_type": ModelType.MOBILE,
                    },
                    {
                        "Rec.lang_type": lang_enum,
                        "Rec.ocr_version": OCRVersion.PPOCRV4,
                        "Rec.model_type": ModelType.MOBILE,
                    },
                    {
                        "Rec.lang_type": lang_enum,
                        "Rec.model_type": ModelType.MOBILE,
                    },
                ]
            last_err = None
            for params in attempts:
                try:
                    self._engine = RapidOCR(params=params)
                    last_err = None
                    break
                except Exception as exc:
                    last_err = exc
            if self._engine is None and last_err is not None:
                raise last_err

            return self._engine

    def extract_text(self, pil_img: Image.Image) -> tuple[str, float]:
        """Run offline OCR on a PIL image and return (text, avg_confidence)."""
        if pil_img is None or pil_img.width < 4 or pil_img.height < 4:
            return ("", 0.0)

        engine = self._get_engine()
        variants = preprocess_for_ocr(pil_img)

        best_text = ""
        best_conf = -1.0
        best_score = -1.0

        for _name, img_bgr in variants:
            res = engine(img_bgr)
            if res is None:
                continue

            boxes = getattr(res, "boxes", None)
            txts = getattr(res, "txts", None)
            scores = getattr(res, "scores", None)

            if boxes is None or txts is None or scores is None or len(txts) == 0:
                continue

            text, conf = _group_lines(list(boxes), list(txts), list(scores))
            if not text:
                continue

            # Prefer high confidence, with a small bonus for reading more actual letters
            alpha_count = sum(1 for ch in text if ch.isalpha())
            rank_score = conf + min(0.08, alpha_count * 0.002)
            if rank_score > best_score:
                best_score = rank_score
                best_text = text
                best_conf = conf

        return (best_text, max(0.0, best_conf))
