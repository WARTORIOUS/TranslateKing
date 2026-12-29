"""Automated tests for TranslateKing offline OCR, detection, translation, and privacy."""

from __future__ import annotations

import os
import pathlib
import re
import sys

import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from i18n import (
    BUILTIN_UI_LANGUAGES,
    LOCALIZED_LANGUAGE_NAMES,
    UI_STRINGS,
    _PLACEHOLDER_RE,
    format_tr,
    get_localized_language_name,
    load_ui_strings,
)
from ocr_engine import OfflineOCR
from ollama_engine import OllamaTranslator, clean_translation_output
from translator_engine import OfflineTranslator, get_all_ai_languages


@pytest.fixture(scope="module")
def translator() -> OfflineTranslator:
    return OfflineTranslator(str(ROOT_DIR / "models" / "argos"))


@pytest.fixture(scope="module")
def ocr() -> OfflineOCR:
    return OfflineOCR(script="auto")


def _render_text_image(
    text: str,
    bg: str,
    fg: str,
    size: tuple[int, int] = (760, 96),
    font_size: int = 28,
    font_candidates: tuple[str, ...] = ("segoeui.ttf",),
) -> Image.Image:
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    font = None
    for fname in font_candidates:
        try:
            font = ImageFont.truetype(fname, font_size)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    draw.text((22, size[1] // 2), text, fill=fg, font=font, anchor="lm")
    return img


def test_default_models_installed(translator: OfflineTranslator) -> None:
    installed = set(translator.get_installed_languages())
    for code in ("fr", "es", "de", "it", "pt", "zh"):
        assert code in installed, f"Missing {code} offline pack"
        assert translator.has_pair(code, "en")
        assert translator.has_pair("en", code)


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("Bonjour ! Où se trouve la gare ?", "fr"),
        ("Merci beaucoup pour votre aide.", "fr"),
        ("¿Dónde está la estación de tren?", "es"),
        ("Guten Tag, wie geht es Ihnen heute?", "de"),
        ("Buongiorno, dove si trova il mercato?", "it"),
        ("Bom dia, onde fica a ponte antiga?", "pt"),
        ("你好！请问最近的旅馆在哪里？", "zh"),
        ("Hej! Hur mår du idag?", "sv"),
        ("Just past the old bridge on your left.", "en"),
    ],
)
def test_language_detection_short_phrases(translator: OfflineTranslator, phrase: str, expected: str) -> None:
    code, conf = translator.detect_language(phrase)
    assert code == expected, f"Expected {expected} for {phrase!r}, got {code!r} ({conf:.2f})"
    assert conf > 0.1


def test_bidirectional_translations(translator: OfflineTranslator) -> None:
    en, ms = translator.translate("Bonjour ! Comment allez-vous aujourd'hui ?", "fr", "en")
    assert en and "how" in en.lower()
    assert ms >= 0

    fr, _ = translator.translate("Thank you very much! I am on my way.", "en", "fr")
    assert fr and any(w in fr.lower() for w in ("merci", "beaucoup"))

    es_en, _ = translator.translate("Buenos días, ¿cómo estás?", "es", "en")
    assert es_en and ("morning" in es_en.lower() or "good" in es_en.lower())

    en_es, _ = translator.translate("Please wait near the tavern.", "en", "es")
    assert en_es

    de_en, _ = translator.translate("Der Drache kommt aus dem Osten.", "de", "en")
    assert de_en and "dragon" in de_en.lower()

    en_de, _ = translator.translate("Watch out for the trap on the left!", "en", "de")
    assert en_de


def test_multiline_translation_preserves_breaks(translator: OfflineTranslator) -> None:
    src = "Bonjour !\nMerci beaucoup."
    out, _ = translator.translate(src, "fr", "en")
    lines = out.splitlines()
    assert len(lines) == 2
    assert "hello" in lines[0].lower() or "hi" in lines[0].lower() or "good" in lines[0].lower()
    assert "thank" in lines[1].lower()


def test_ocr_light_french_accents(ocr: OfflineOCR) -> None:
    img = _render_text_image("Bonjour ! Où est la gare ? Merci beaucoup.", bg="#ffffff", fg="#111827")
    text, conf = ocr.extract_text(img)
    low = text.lower()
    assert "bonjour" in low
    assert "gare" in low
    assert "merci" in low
    assert "ù" in low, f"Expected accented 'ù' in OCR output, got: {text!r}"
    assert conf > 0.7


def test_ocr_dark_game_hud_french_accents(ocr: OfflineOCR) -> None:
    img = _render_text_image("Attention ! Le dragon arrive à l'est.", bg="#141824", fg="#f8e3a1")
    text, conf = ocr.extract_text(img)
    low = text.lower()
    assert "attention" in low
    assert "dragon" in low
    assert "arrive" in low
    assert "à" in low, f"Expected accented 'à' in dark HUD OCR output, got: {text!r}"
    assert conf > 0.7


def test_end_to_end_ocr_detect_translate_reply(ocr: OfflineOCR, translator: OfflineTranslator) -> None:
    # 1. Capture simulated French game dialogue
    img = _render_text_image("Où se trouve la taverne la plus proche ?", bg="#181c24", fg="#f3f4f6")
    extracted, _ = ocr.extract_text(img)
    assert extracted

    # 2. Auto-detect language
    lang, _ = translator.detect_language(extracted)
    assert lang == "fr", f"Expected fr from {extracted!r}, got {lang!r}"

    # 3. Translate incoming text to English
    en_text, _ = translator.translate(extracted, lang, "en")
    assert "tavern" in en_text.lower() or "where" in en_text.lower()

    # 4. Translate English reply back to detected language (French)
    reply_fr, _ = translator.translate("Just past the old bridge on your left!", "en", lang)
    assert reply_fr and any(w in reply_fr.lower() for w in ("pont", "gauche"))


def test_chinese_bidirectional_translation(translator: OfflineTranslator) -> None:
    en_out, _ = translator.translate("你好！请问最近的旅馆在哪里？", "zh", "en")
    assert en_out and any(w in en_out.lower() for w in ("hello", "hi", "hotel", "inn", "where")), f"Unexpected zh->en: {en_out!r}"

    zh_out, _ = translator.translate("Thank you very much! Follow me.", "en", "zh")
    assert zh_out and any("\u4e00" <= ch <= "\u9fff" for ch in zh_out), f"Unexpected en->zh: {zh_out!r}"


def test_ocr_chinese_light_and_dark_end_to_end(ocr: OfflineOCR, translator: OfflineTranslator) -> None:
    cjk_fonts = ("msyh.ttc", "msyhbd.ttc", "simsun.ttc", "simhei.ttf")
    sample_zh = "你好！请问最近的旅馆在哪里？"

    for bg, fg in (("#ffffff", "#111827"), ("#141824", "#f8e3a1")):
        img = _render_text_image(sample_zh, bg=bg, fg=fg, size=(760, 108), font_size=34, font_candidates=cjk_fonts)
        extracted, conf = ocr.extract_text(img)
        assert extracted, f"Empty OCR output for Chinese image bg={bg}"
        cjk_chars = sum(1 for ch in extracted if "\u4e00" <= ch <= "\u9fff")
        assert cjk_chars >= 6, f"Expected Chinese chars in OCR output (bg={bg}), got {extracted!r}"
        assert conf > 0.7

        lang, _ = translator.detect_language(extracted)
        assert lang == "zh", f"Expected zh from {extracted!r}, got {lang!r}"

        en_text, _ = translator.translate(extracted, lang, "en")
        assert en_text and any(w in en_text.lower() for w in ("hello", "hi", "hotel", "inn", "where", "nearest"))

        zh_reply, _ = translator.translate("Follow me, it is over there.", "en", lang)
        assert zh_reply and any("\u4e00" <= ch <= "\u9fff" for ch in zh_reply)


def test_pivot_translations_any_to_any(translator: OfflineTranslator) -> None:
    # German <-> French via offline English pivot
    assert translator.has_pair("de", "fr")
    assert translator.has_pair("fr", "de")
    fr_out, ms1 = translator.translate("Guten Tag! Wo ist die nächste Taverne?", "de", "fr")
    assert fr_out and any(w in fr_out.lower() for w in ("bonjour", "taverne", "où")), f"Unexpected de->fr: {fr_out!r}"
    assert ms1 >= 0

    de_out, _ = translator.translate("Juste après le vieux pont à gauche.", "fr", "de")
    assert de_out and any(w in de_out.lower() for w in ("brücke", "links", "alt")), f"Unexpected fr->de: {de_out!r}"

    # Spanish <-> French via offline English pivot
    assert translator.has_pair("es", "fr")
    es_to_fr, _ = translator.translate("Muchas gracias por tu ayuda.", "es", "fr")
    assert es_to_fr and any(w in es_to_fr.lower() for w in ("merci", "aide")), f"Unexpected es->fr: {es_to_fr!r}"

    fr_to_es, _ = translator.translate("Où est la gare la plus proche ?", "fr", "es")
    assert fr_to_es and any(w in fr_to_es.lower() for w in ("dónde", "donde", "estación", "estacion")), f"Unexpected fr->es: {fr_to_es!r}"

    # Chinese <-> French via offline English pivot
    assert translator.has_pair("zh", "fr")
    zh_to_fr, _ = translator.translate("你好！谢谢你的帮助。", "zh", "fr")
    assert zh_to_fr and any(w in zh_to_fr.lower() for w in ("bonjour", "salut", "merci")), f"Unexpected zh->fr: {zh_to_fr!r}"

    fr_to_zh, _ = translator.translate("Merci beaucoup ! Suivez-moi.", "fr", "zh")
    assert fr_to_zh and any("\u4e00" <= ch <= "\u9fff" for ch in fr_to_zh), f"Unexpected fr->zh: {fr_to_zh!r}"


def test_i18n_builtin_languages_complete_and_safe() -> None:
    en_keys = set(UI_STRINGS["en"].keys())
    sample_args = {
        "lang": "French",
        "src": "German",
        "dst": "French",
        "ms": 42,
        "ms1": 30,
        "ms2": 25,
        "pct": 98,
        "hotkey": "Ctrl+Alt+T",
        "error": "oops",
        "script": "Auto",
        "count": 12,
        "code": "FR",
        "model": "qwen3:4b-instruct",
        "vram": "2.6",
        "ver": "0.40.26",
        "info": "qwen3:4b-instruct (2.6 GB)",
        "query": "Sw",
        "top": "Swedish",
    }
    for lang in BUILTIN_UI_LANGUAGES:
        assert lang in UI_STRINGS, f"Missing UI table for {lang}"
        assert lang in LOCALIZED_LANGUAGE_NAMES, f"Missing localised language names for {lang}"
        table = UI_STRINGS[lang]
        missing = en_keys - set(table.keys())
        assert not missing, f"Language {lang} missing keys: {sorted(missing)}"

        for key in en_keys:
            en_ph = set(_PLACEHOLDER_RE.findall(UI_STRINGS["en"][key]))
            lang_ph = set(_PLACEHOLDER_RE.findall(table[key]))
            assert lang_ph == en_ph, f"Placeholder mismatch for {lang}.{key}: {lang_ph} != {en_ph}"
            formatted = table[key].format(**sample_args)
            assert formatted.strip(), f"Empty formatted string for {lang}.{key}"
            assert format_tr(load_ui_strings(lang), key, **sample_args) == formatted

        assert get_localized_language_name("de", lang)
        assert get_localized_language_name("en", lang)


def test_ollama_model_filtering_and_default_pick(monkeypatch: pytest.MonkeyPatch) -> None:
    ol = OllamaTranslator()
    fake_payload = {
        "models": [
            {"name": "nomic-embed-text:latest", "size": 300_000_000, "details": {"family": "nomic-bert"}},
            {"name": "pearch:latest", "size": 13_000_000_000, "details": {"family": "nemotron_h"}},
            {"name": "qwen3.8:27b", "size": 17_000_000_000, "details": {"family": "qwen35"}},
            {"name": "qwen3:4b-instruct", "size": 2_500_000_000, "details": {"family": "qwen3"}},
            {"name": "gemma4:12b", "size": 8_000_000_000, "details": {"family": "gemma4"}},
        ]
    }
    monkeypatch.setattr(ol, "_request_json", lambda method, path, payload=None, timeout=2.0: fake_payload)
    models = ol.list_models(include_experimental=True)
    names = [m["name"] for m in models]
    assert "nomic-embed-text:latest" not in names
    assert "pearch:latest" in names
    assert names[0] == "qwen3:4b-instruct"
    assert names[-1] == "pearch:latest"
    assert ol.pick_default_model(models) == "qwen3:4b-instruct"

    # Experimental models are never picked over normal models
    exp_only_plus_normal = [
        {"name": "charles_ai:latest", "experimental": True},
        {"name": "my-custom-llama:8b", "experimental": False},
    ]
    assert ol.pick_default_model(exp_only_plus_normal) == "my-custom-llama:8b"


def test_ollama_output_sanitization() -> None:
    raw = '<think>Let me translate this carefully.</think>\n"Nice job dude, you handled that boss!"'
    assert clean_translation_output(raw, "Mdrr bien joué mec !") == "Nice job dude, you handled that boss!"

    # Preserve outer quotes when the source text itself was quoted
    assert clean_translation_output('"Bonjour"', '"Hello"') == '"Bonjour"'

    # Strip unclosed trailing <think> block defensively
    assert clean_translation_output("Salut !<think>extra reasoning", "Hi!") == "Salut !"


def test_ollama_chat_payload_and_unload_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    import io
    import json
    import urllib.request

    captured: list[tuple[str, dict]] = []

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=2.0):
        body = json.loads(req.data.decode("utf-8")) if req.data else {}
        captured.append((req.full_url, body))
        reply = {"message": {"content": "Well played!"}}
        return _FakeResp(json.dumps(reply).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    ol = OllamaTranslator()
    out, ms = ol.translate("Bien joué !", "fr", "en", model="qwen3:4b-instruct")
    assert out == "Well played!"
    assert ms >= 0
    assert captured[0][0].endswith("/api/chat")
    chat_payload = captured[0][1]
    assert chat_payload["stream"] is False
    assert chat_payload["think"] is False
    assert chat_payload["options"]["temperature"] <= 0.2

    assert ol.unload_model("qwen3:4b-instruct") is True
    assert captured[1][1]["keep_alive"] == 0

    ok, _, err = ol.warm_up("qwen3:4b-instruct", keep_alive="5m")
    assert ok, err
    assert captured[2][1]["options"]["num_ctx"] == 2048


def test_ollama_reply_context_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    import io
    import json
    import urllib.request

    captured: list[dict] = []

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=2.0):
        captured.append(json.loads(req.data.decode("utf-8")))
        return _FakeResp(json.dumps({"message": {"content": "Merci beaucoup !"}}).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    ol = OllamaTranslator()

    # Without context: prompt should not include optional context block
    ol.translate("Thanks a lot!", "en", "fr", model="qwen3:4b-instruct")
    sys_no_ctx = captured[0]["messages"][0]["content"]
    assert "Optional read-only context" not in sys_no_ctx

    # With context: prompt includes the read-only context and inaccuracy disclaimer
    ol.translate(
        "Thanks a lot!",
        "en",
        "fr",
        model="qwen3:4b-instruct",
        context_incoming="Tiens, prends cette potion !",
    )
    sys_with_ctx = captured[1]["messages"][0]["content"]
    assert "Optional read-only context" in sys_with_ctx
    assert "may be inaccurate" in sys_with_ctx
    assert "Tiens, prends cette potion !" in sys_with_ctx


def test_ai_language_catalog_and_fast_filter() -> None:
    import importlib.machinery
    import importlib.util

    all_codes = get_all_ai_languages()
    assert len(all_codes) >= 100, f"Expected 100+ AI languages, got {len(all_codes)}"
    for required in ("en", "sv", "de", "fr", "ja", "ko", "sw", "cy", "is", "ar", "hi", "zh"):
        assert required in all_codes, f"Missing {required} in AI language catalogue"

    tk_path = SRC_DIR / "translateking.pyw"
    loader = importlib.machinery.SourceFileLoader("translateking_mod", str(tk_path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    tk_mod = importlib.util.module_from_spec(spec)
    loader.exec_module(tk_mod)

    # English prefix filtering: "Sw" ranks Swahili & Swedish before substring matches (e.g. Tswana)
    sw_matches = tk_mod.filter_language_codes(all_codes, "Sw", lambda c: get_localized_language_name(c, "en"))
    assert sw_matches[:2] == ["sw", "sv"]
    assert all(
        "sw" in get_localized_language_name(c, "en").lower() or "sw" in c
        for c in sw_matches
    )

    # Exact code match ranks first
    sv_matches = tk_mod.filter_language_codes(all_codes, "sv", lambda c: get_localized_language_name(c, "en"))
    assert sv_matches[0] == "sv"

    # "Fr" ranks French first
    fr_matches = tk_mod.filter_language_codes(all_codes, "Fr", lambda c: get_localized_language_name(c, "en"))
    assert fr_matches[0] == "fr"

    # Localised French query "Suéd" matches Swedish (Suédois)
    sued_matches = tk_mod.filter_language_codes(all_codes, "Suéd", lambda c: get_localized_language_name(c, "fr"))
    assert "sv" in sued_matches


def test_ollama_live_translation_and_vram_unload() -> None:
    ol = OllamaTranslator()
    status = ol.get_status(timeout=1.5)
    if status["state"] != "connected":
        pytest.skip("Local Ollama daemon not running")
    models = ol.list_models(include_experimental=True)
    if not any(m["name"] == "qwen3:4b-instruct" for m in models):
        pytest.skip("qwen3:4b-instruct not installed locally")

    try:
        ok, warm_ms, err = ol.warm_up("qwen3:4b-instruct", keep_alive="2m")
        assert ok, f"Warm-up failed: {err}"
        assert warm_ms >= 0

        en_out, _ = ol.translate("Mdrr bien joué mec, t'as géré ce boss !", "fr", "en", model="qwen3:4b-instruct")
        assert en_out and "<think>" not in en_out.lower()
        assert any(w in en_out.lower() for w in ("boss", "good", "nice", "well", "played", "dude", "bro", "lol"))

        fr_out, _ = ol.translate("Thanks! Wait by the tavern while I repair my gear.", "en", "fr", model="qwen3:4b-instruct")
        assert fr_out and "<think>" not in fr_out.lower()
        assert any(w in fr_out.lower() for w in ("merci", "taverne", "attends", "équipement"))
    finally:
        ol.unload_model("qwen3:4b-instruct", timeout=5.0)
        running = ol.get_running_models(timeout=2.0)
        assert not any(r["name"] == "qwen3:4b-instruct" for r in running), f"Model left in VRAM: {running}"


def test_privacy_hygiene() -> None:
    forbidden = [
        re.compile(r"david@dwbeck\.com", re.I),
        re.compile(r"yahoo\.com", re.I),
        re.compile(r"c:\\users\\warto", re.I),
        re.compile(r"g:\\antigravity", re.I),
    ]
    checked = 0
    for path in SRC_DIR.rglob("*"):
        if path.suffix.lower() not in (".py", ".pyw", ".md", ".txt", ".json"):
            continue
        txt = path.read_text(encoding="utf-8", errors="ignore")
        checked += 1
        for rx in forbidden:
            assert not rx.search(txt), f"Forbidden string matching {rx.pattern!r} in {path}"
    assert checked >= 4
