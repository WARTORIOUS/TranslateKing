"""Offline language detection (Lingua) and neural translation (CTranslate2 + SentencePiece)."""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from typing import Callable

import ctranslate2
import sentencepiece as spm
from lingua import Language, LanguageDetectorBuilder

try:
    from .download_models import (
        DEFAULT_MODELS_DIR,
        download_and_install_pair,
        fetch_argos_index,
        get_available_english_languages,
    )
except ImportError:
    from download_models import (
        DEFAULT_MODELS_DIR,
        download_and_install_pair,
        fetch_argos_index,
        get_available_english_languages,
    )

# Clean mapping from ISO 639-1 / 639-3 codes to friendly English names (100+ native LLM languages)
LANGUAGE_NAMES: dict[str, str] = {
    "af": "Afrikaans",
    "sq": "Albanian",
    "am": "Amharic",
    "ar": "Arabic",
    "hy": "Armenian",
    "as": "Assamese",
    "az": "Azerbaijani",
    "eu": "Basque",
    "be": "Belarusian",
    "bn": "Bengali",
    "bs": "Bosnian",
    "bg": "Bulgarian",
    "my": "Burmese",
    "yue": "Cantonese",
    "ca": "Catalan",
    "ceb": "Cebuano",
    "zh": "Chinese",
    "zt": "Chinese (Traditional)",
    "hr": "Croatian",
    "cs": "Czech",
    "da": "Danish",
    "nl": "Dutch",
    "en": "English",
    "eo": "Esperanto",
    "et": "Estonian",
    "fi": "Finnish",
    "fr": "French",
    "gl": "Galician",
    "lg": "Ganda",
    "ka": "Georgian",
    "de": "German",
    "el": "Greek",
    "gu": "Gujarati",
    "ht": "Haitian Creole",
    "ha": "Hausa",
    "he": "Hebrew",
    "hi": "Hindi",
    "hu": "Hungarian",
    "is": "Icelandic",
    "ig": "Igbo",
    "id": "Indonesian",
    "ga": "Irish",
    "it": "Italian",
    "ja": "Japanese",
    "jv": "Javanese",
    "kn": "Kannada",
    "kk": "Kazakh",
    "km": "Khmer",
    "ko": "Korean",
    "ku": "Kurdish",
    "ky": "Kyrgyz",
    "lo": "Lao",
    "la": "Latin",
    "lv": "Latvian",
    "lt": "Lithuanian",
    "lb": "Luxembourgish",
    "mk": "Macedonian",
    "mg": "Malagasy",
    "ms": "Malay",
    "ml": "Malayalam",
    "mt": "Maltese",
    "mi": "Maori",
    "mr": "Marathi",
    "mn": "Mongolian",
    "ne": "Nepali",
    "nb": "Norwegian",
    "nn": "Norwegian Nynorsk",
    "or": "Odia",
    "ps": "Pashto",
    "fa": "Persian",
    "pl": "Polish",
    "pt": "Portuguese",
    "pa": "Punjabi",
    "ro": "Romanian",
    "ru": "Russian",
    "sm": "Samoan",
    "gd": "Scottish Gaelic",
    "sr": "Serbian",
    "sn": "Shona",
    "sd": "Sindhi",
    "si": "Sinhala",
    "sk": "Slovak",
    "sl": "Slovenian",
    "so": "Somali",
    "st": "Sotho",
    "es": "Spanish",
    "su": "Sundanese",
    "sw": "Swahili",
    "sv": "Swedish",
    "tl": "Tagalog",
    "tg": "Tajik",
    "ta": "Tamil",
    "tt": "Tatar",
    "te": "Telugu",
    "th": "Thai",
    "bo": "Tibetan",
    "ts": "Tsonga",
    "tn": "Tswana",
    "tr": "Turkish",
    "tk": "Turkmen",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "ug": "Uyghur",
    "uz": "Uzbek",
    "vi": "Vietnamese",
    "cy": "Welsh",
    "xh": "Xhosa",
    "yi": "Yiddish",
    "yo": "Yoruba",
    "zu": "Zulu",
}

# Mapping from all 75 Lingua Language enums -> ISO 639-1 code
_LINGUA_TO_ISO: dict[Language, str] = {
    lang: lang.iso_code_639_1.name.lower() for lang in Language.all()
}

_ISO_TO_LINGUA: dict[str, Language] = {v: k for k, v in _LINGUA_TO_ISO.items()}

# Fast sentence boundary splitter that preserves abbreviations reasonably well
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?…。！？])\s+")


def get_language_name(code: str) -> str:
    if not code:
        return "Unknown"
    return LANGUAGE_NAMES.get(code.lower(), code.upper())


def get_all_ai_languages() -> list[str]:
    """Return all supported LLM language codes sorted alphabetically by English name."""
    return sorted(LANGUAGE_NAMES.keys(), key=lambda c: LANGUAGE_NAMES[c].lower())


class LanguageDetector:
    """Thread-safe lazy wrapper around Lingua for accurate short-phrase detection."""

    def __init__(self, installed_codes: list[str] | None = None) -> None:
        self._lock = threading.Lock()
        self._full_detector = None
        self._installed_codes = [c.lower() for c in (installed_codes or []) if c.lower() in _ISO_TO_LINGUA]

    def update_installed_codes(self, codes: list[str]) -> None:
        with self._lock:
            self._installed_codes = [c.lower() for c in codes if c.lower() in _ISO_TO_LINGUA]

    def _get_detector(self):
        with self._lock:
            if self._full_detector is None:
                langs = list(_LINGUA_TO_ISO.keys())
                self._full_detector = (
                    LanguageDetectorBuilder.from_languages(*langs)
                    .with_preloaded_language_models()
                    .build()
                )
            return self._full_detector

    def detect(self, text: str, allow_english: bool = True) -> tuple[str, float]:
        """Return (iso_code, confidence). Handles short game-chat phrases well."""
        cleaned = (text or "").strip()
        if not cleaned:
            return ("", 0.0)

        # Ignore pure punctuation / digits
        if not any(ch.isalpha() for ch in cleaned):
            return ("", 0.0)

        detector = self._get_detector()
        confidences = detector.compute_language_confidence_values(cleaned)
        if not confidences:
            return ("", 0.0)

        # Small gentle bias toward installed languages on ultra-short ambiguous words
        installed_set = set(self._installed_codes) | {"en"}
        best_code = ""
        best_score = -1.0
        raw_conf = 0.0

        for item in confidences[:8]:
            code = _LINGUA_TO_ISO.get(item.language, "")
            if not code:
                continue
            if not allow_english and code == "en":
                continue
            score = float(item.value)
            if len(cleaned) < 25 and code in installed_set:
                score *= 1.12
            if score > best_score:
                best_score = score
                best_code = code
                raw_conf = float(item.value)

        if not best_code:
            return ("", 0.0)
        return (best_code, min(1.0, raw_conf))


class MissingLanguagePackError(RuntimeError):
    """Raised when the user tries to translate with a pack not yet downloaded."""

    def __init__(self, from_code: str, to_code: str) -> None:
        self.from_code = from_code
        self.to_code = to_code
        target_lang = to_code if from_code == "en" else from_code
        name = get_language_name(target_lang)
        super().__init__(
            f"{name} ({target_lang.upper()}) offline pack is not installed. "
            f"Open Languages → Manage Offline Languages to download it."
        )


def _split_sentences(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped:
        return []
    parts = [p.strip() for p in _SENT_SPLIT_RE.split(stripped) if p.strip()]
    return parts or [stripped]


class _LoadedModel:
    __slots__ = ("translator", "mode", "src_sp", "tgt_sp", "bpe", "moses_tok", "moses_detok")

    def __init__(self, model_dir: str, from_code: str = "en", to_code: str = "en") -> None:
        ct2_dir = os.path.join(model_dir, "model")
        sp_path = os.path.join(model_dir, "sentencepiece.model")
        bpe_sp_path = os.path.join(model_dir, "bpe.model")
        src_sp_path = os.path.join(model_dir, "source.spm")
        tgt_sp_path = os.path.join(model_dir, "target.spm")

        self.src_sp = None
        self.tgt_sp = None
        self.bpe = None
        self.moses_tok = None
        self.moses_detok = None

        if os.path.isfile(sp_path):
            sp = spm.SentencePieceProcessor(model_file=sp_path)
            self.src_sp = sp
            self.tgt_sp = sp
            self.mode = "sp"
        elif os.path.isfile(src_sp_path) and os.path.isfile(tgt_sp_path):
            self.src_sp = spm.SentencePieceProcessor(model_file=src_sp_path)
            self.tgt_sp = spm.SentencePieceProcessor(model_file=tgt_sp_path)
            self.mode = "sp"
        elif os.path.isfile(bpe_sp_path):
            with open(bpe_sp_path, "rb") as probe:
                head = probe.read(64)
            if head.startswith(b"#version:"):
                from sacremoses import MosesDetokenizer, MosesTokenizer
                from subword_nmt.apply_bpe import BPE

                with open(bpe_sp_path, "r", encoding="utf-8") as bpe_fp:
                    self.bpe = BPE(bpe_fp)
                self.moses_tok = MosesTokenizer(lang=from_code)
                self.moses_detok = MosesDetokenizer(lang=to_code)
                self.mode = "bpe"
            else:
                sp = spm.SentencePieceProcessor(model_file=bpe_sp_path)
                self.src_sp = sp
                self.tgt_sp = sp
                self.mode = "sp"
        else:
            raise FileNotFoundError(f"Missing SentencePiece/BPE model in {model_dir}")

        self.translator = ctranslate2.Translator(
            ct2_dir,
            device="cpu",
            compute_type="int8",
            inter_threads=1,
            intra_threads=max(1, min(4, os.cpu_count() or 2)),
        )

    def encode(self, sentence: str) -> list[str]:
        if self.mode == "bpe":
            toks = self.moses_tok.tokenize(sentence, aggressive_dash_splits=True, escape=True)
            return self.bpe.process_line(" ".join(toks)).split()
        return self.src_sp.encode(sentence, out_type=str)

    def decode(self, tokens: list[str]) -> str:
        if self.mode == "bpe":
            joined = " ".join(tokens)
            merged = re.sub(r"@@ ", "", joined)
            if merged.endswith("@@"):
                merged = merged[:-2]
            raw = self.moses_detok.detokenize(merged.split(), unescape=True)
        else:
            raw = self.tgt_sp.decode(tokens)
        # Clean stray SentencePiece word-boundary markers (e.g. Argos pt_en v1.9)
        cleaned = raw.replace("\u2581", " ")
        return re.sub(r"\s{2,}", " ", cleaned).strip()


class OfflineTranslator:
    """Lazy, thread-safe CTranslate2 + SentencePiece offline translation engine."""

    def __init__(self, models_dir: str = DEFAULT_MODELS_DIR) -> None:
        self.models_dir = models_dir
        os.makedirs(self.models_dir, exist_ok=True)
        self._cache: dict[tuple[str, str], _LoadedModel] = {}
        self._lock = threading.Lock()
        self.detector = LanguageDetector(self.get_installed_languages())

    def get_installed_pairs(self) -> set[tuple[str, str]]:
        pairs: set[tuple[str, str]] = set()
        if not os.path.isdir(self.models_dir):
            return pairs
        for entry in os.listdir(self.models_dir):
            if "_" not in entry or entry.startswith("."):
                continue
            full = os.path.join(self.models_dir, entry)
            if not os.path.isdir(full):
                continue
            if not os.path.isfile(os.path.join(full, "model", "model.bin")):
                continue
            parts = entry.split("_", 1)
            if len(parts) == 2:
                pairs.add((parts[0].lower(), parts[1].lower()))
        return pairs

    def get_installed_languages(self) -> list[str]:
        """Return ISO codes of non-English languages with at least <lang>->en or en-><lang>."""
        pairs = self.get_installed_pairs()
        langs: set[str] = set()
        for fc, tc in pairs:
            if tc == "en" and fc != "en":
                langs.add(fc)
            if fc == "en" and tc != "en":
                langs.add(tc)
        return sorted(langs, key=lambda c: get_language_name(c).lower())

    def get_supported_languages(self) -> list[str]:
        """Return English plus all installed non-English language codes."""
        return ["en"] + self.get_installed_languages()

    def has_pair(self, from_code: str, to_code: str) -> bool:
        fc = (from_code or "").lower()
        tc = (to_code or "").lower()
        if fc == tc:
            return True
        pairs = self.get_installed_pairs()
        if (fc, tc) in pairs:
            return True
        # Offline 2-hop English pivot (e.g. de -> en -> fr)
        if fc != "en" and tc != "en":
            return (fc, "en") in pairs and ("en", tc) in pairs
        return False

    def _get_model(self, from_code: str, to_code: str) -> _LoadedModel:
        key = (from_code.lower(), to_code.lower())
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                return cached
            model_dir = os.path.join(self.models_dir, f"{key[0]}_{key[1]}")
            if not os.path.isfile(os.path.join(model_dir, "model", "model.bin")):
                raise MissingLanguagePackError(key[0], key[1])
            loaded = _LoadedModel(model_dir, from_code=key[0], to_code=key[1])
            self._cache[key] = loaded
            return loaded

    def detect_language(self, text: str, allow_english: bool = True) -> tuple[str, float]:
        return self.detector.detect(text, allow_english=allow_english)

    def _translate_direct(self, raw: str, fc: str, tc: str) -> tuple[str, int]:
        t0 = time.perf_counter()
        loaded = self._get_model(fc, tc)
        lines = raw.splitlines()
        line_spans: list[tuple[int, int]] = []
        sentences: list[str] = []

        for line in lines:
            sents = _split_sentences(line)
            start = len(sentences)
            sentences.extend(sents)
            end = len(sentences)
            line_spans.append((start, end))

        if not sentences:
            return ("", 0)

        token_batches = [loaded.encode(s) for s in sentences]
        results = loaded.translator.translate_batch(
            token_batches,
            beam_size=4,
            max_batch_size=16,
            return_scores=False,
        )
        decoded = [loaded.decode(res.hypotheses[0]) if res.hypotheses else "" for res in results]

        out_lines = []
        for start, end in line_spans:
            if start == end:
                out_lines.append("")
            else:
                out_lines.append(" ".join(x for x in decoded[start:end] if x))

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return ("\n".join(out_lines).strip(), elapsed_ms)

    def translate(self, text: str, from_code: str, to_code: str) -> tuple[str, int]:
        """Translate text offline (directly or via English pivot) and return (text, elapsed_ms)."""
        raw = text or ""
        if not raw.strip():
            return ("", 0)

        fc = from_code.lower()
        tc = to_code.lower()
        if fc == tc:
            return (raw.strip(), 0)

        pairs = self.get_installed_pairs()
        if (fc, tc) in pairs:
            return self._translate_direct(raw, fc, tc)

        if fc != "en" and tc != "en":
            # Verify both legs exist so errors point at the exact missing pack
            if (fc, "en") not in pairs:
                raise MissingLanguagePackError(fc, "en")
            if ("en", tc) not in pairs:
                raise MissingLanguagePackError("en", tc)
            mid, ms1 = self._translate_direct(raw, fc, "en")
            if not mid.strip():
                return ("", ms1)
            out, ms2 = self._translate_direct(mid, "en", tc)
            return (out, ms1 + ms2)

        return self._translate_direct(raw, fc, tc)

    def install_language_pair(
        self,
        lang_code: str,
        progress_cb: Callable[[str, float], None] | None = None,
    ) -> None:
        """Download both <lang>->en and en-><lang> packs."""
        code = lang_code.lower()
        index = fetch_argos_index()

        def _cb1(msg: str, frac: float) -> None:
            if progress_cb:
                progress_cb(msg, frac * 0.5)

        def _cb2(msg: str, frac: float) -> None:
            if progress_cb:
                progress_cb(msg, 0.5 + frac * 0.5)

        download_and_install_pair(code, "en", models_dir=self.models_dir, index=index, progress_cb=_cb1)
        download_and_install_pair("en", code, models_dir=self.models_dir, index=index, progress_cb=_cb2)
        with self._lock:
            self._cache.pop((code, "en"), None)
            self._cache.pop(("en", code), None)
        self.detector.update_installed_codes(self.get_installed_languages())

    def remove_language_pair(self, lang_code: str) -> None:
        code = lang_code.lower()
        with self._lock:
            self._cache.pop((code, "en"), None)
            self._cache.pop(("en", code), None)
        for pair in (f"{code}_en", f"en_{code}"):
            full = os.path.join(self.models_dir, pair)
            if os.path.isdir(full):
                shutil.rmtree(full, ignore_errors=True)
        self.detector.update_installed_codes(self.get_installed_languages())

    def list_remote_languages(self) -> list[dict]:
        return get_available_english_languages()
