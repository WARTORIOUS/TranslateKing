"""TranslateKing — Offline Screen OCR & Two-Way Translator.

Capture text from any game, app, or browser, detect its language automatically,
translate it into English as soon as you release the selection, and type an
English reply to translate it straight back into the detected language.
"""

from __future__ import annotations

import os
import sys

# ─── Self-Contained Venv Bootstrapper ────────────────────────────────────────
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.dirname(_SRC_DIR)
_VENV_DIR = os.path.join(_ROOT_DIR, ".venv")
_IS_HEADLESS = "--demo-screenshot" in sys.argv or "--test" in sys.argv

if os.name == "nt":
    _VENV_PY = os.path.join(
        _VENV_DIR,
        "Scripts",
        "python.exe" if (_IS_HEADLESS or sys.executable.lower().endswith("python.exe")) else "pythonw.exe",
    )
else:
    _VENV_PY = os.path.join(_VENV_DIR, "bin", "python3")

if (
    not getattr(sys, "frozen", False)
    and os.path.exists(_VENV_PY)
    and os.path.normcase(os.path.abspath(sys.prefix)) != os.path.normcase(os.path.abspath(_VENV_DIR))
):
    import subprocess

    subprocess.Popen([_VENV_PY, os.path.abspath(__file__), *sys.argv[1:]], cwd=_ROOT_DIR)
    sys.exit(0)

# Ensure crisp high-DPI scaling on Windows
if sys.platform == "win32":
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import json
import queue
import threading
import tkinter as tk
import tkinter.messagebox as mb
import tkinter.ttk as ttk
import webbrowser

from PIL import Image, ImageTk

from app_icon import generate_icons
from i18n import (
    BUILTIN_UI_LANGUAGES,
    build_dynamic_ui_cache,
    format_tr,
    get_localized_language_name,
    get_native_language_name,
    load_ui_strings,
)
from ocr_engine import SCRIPT_OPTIONS, OfflineOCR
from ollama_engine import (
    OLLAMA_DOWNLOAD_PAGE_URL,
    OLLAMA_LIBRARY_URL,
    RECOMMENDED_LLM_MODELS,
    OllamaTranslator,
)
from screen_capture import GlobalHotkeyManager, ScreenSnipOverlay, format_hotkey_label
from translator_engine import (
    LANGUAGE_NAMES,
    MissingLanguagePackError,
    OfflineTranslator,
    get_all_ai_languages,
    get_language_name,
)

def _resolve_app_dirs() -> tuple[str, str, str]:
    """Return (data_dir, models_dir, assets_dir) for source, portable, and installed builds."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        meipass = getattr(sys, "_MEIPASS", exe_dir)
        assets_cand = os.path.join(meipass, "assets")
        if not os.path.isdir(assets_cand):
            assets_cand = os.path.join(exe_dir, "assets")
        if os.path.isfile(os.path.join(exe_dir, "portable.txt")):
            data_dir = os.path.join(exe_dir, "data")
            models_dir = os.path.join(exe_dir, "models", "argos")
        elif sys.platform == "win32":
            base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "TranslateKing")
            data_dir = os.path.join(base, "data")
            models_dir = os.path.join(base, "models", "argos")
        elif sys.platform == "darwin":
            base = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "TranslateKing")
            data_dir = os.path.join(base, "data")
            models_dir = os.path.join(base, "models", "argos")
        else:
            xdg = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
            base = os.path.join(xdg, "TranslateKing")
            data_dir = os.path.join(base, "data")
            models_dir = os.path.join(base, "models", "argos")
        return data_dir, models_dir, assets_cand
    return (
        os.path.join(_ROOT_DIR, "data"),
        os.path.join(_ROOT_DIR, "models", "argos"),
        os.path.join(_SRC_DIR, "assets"),
    )


APP_NAME = "TranslateKing"
APP_VERSION = "1.0.0"

DATA_DIR, MODELS_DIR, ASSETS_DIR = _resolve_app_dirs()
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")

FONT_FAMILY = "Segoe UI" if sys.platform == "win32" else ("Helvetica Neue" if sys.platform == "darwin" else "DejaVu Sans")

THEMES: dict[str, dict[str, str]] = {
    "Classic Light": {
        "bg": "#f3f5f4",
        "panel": "#ffffff",
        "bar": "#e8eeec",
        "text_bg": "#ffffff",
        "text_bg_ro": "#f7faf9",
        "fg": "#17211e",
        "fg_muted": "#4b5f59",
        "border": "#c5d3ce",
        "accent": "#0f766e",
        "accent_hover": "#115e59",
        "accent_fg": "#ffffff",
        "pin_bg": "#f5b942",
        "pin_fg": "#1e1b10",
        "btn_bg": "#e3ebe8",
        "btn_fg": "#17211e",
        "btn_hover": "#d3e0db",
        "select_bg": "#99f6e4",
        "select_fg": "#111827",
        "badge_bg": "#d1fae5",
        "badge_fg": "#065f46",
        "sash": "#cbd5d1",
    },
    "Warm Sepia": {
        "bg": "#f3ebdd",
        "panel": "#fbf6ec",
        "bar": "#e8dcc7",
        "text_bg": "#fffdf7",
        "text_bg_ro": "#f6efe2",
        "fg": "#2f2419",
        "fg_muted": "#6e5a44",
        "border": "#d6c6ad",
        "accent": "#8c4f1e",
        "accent_hover": "#6f3d16",
        "accent_fg": "#ffffff",
        "pin_bg": "#d9941e",
        "pin_fg": "#1f170b",
        "btn_bg": "#e7dac2",
        "btn_fg": "#2f2419",
        "btn_hover": "#dbcaa9",
        "select_bg": "#f6d5a8",
        "select_fg": "#24190e",
        "badge_bg": "#ede0c7",
        "badge_fg": "#6f3d16",
        "sash": "#d1bfa2",
    },
    "Dark": {
        "bg": "#15191d",
        "panel": "#1d2329",
        "bar": "#1a2026",
        "text_bg": "#111519",
        "text_bg_ro": "#171c22",
        "fg": "#edf2f0",
        "fg_muted": "#9aa8a4",
        "border": "#303a43",
        "accent": "#10b981",
        "accent_hover": "#059669",
        "accent_fg": "#0b1411",
        "pin_bg": "#f5b942",
        "pin_fg": "#1b160a",
        "btn_bg": "#273038",
        "btn_fg": "#e5ecea",
        "btn_hover": "#323e48",
        "select_bg": "#0f766e",
        "select_fg": "#ffffff",
        "badge_bg": "#12382f",
        "badge_fg": "#6ee7b7",
        "sash": "#2a333c",
    },
}

DEFAULT_SETTINGS = {
    "theme": "Warm Sepia",
    "font_size": 12,
    "pinned": False,
    "geometry": "620x760",
    "home_lang": "en",
    "active_lang": "fr",
    "translation_engine": "nmt",
    "ollama_model": "",
    "ollama_keep_alive": "10m",
    "ollama_auto_warmup": True,
    "ollama_unload_on_exit": True,
    "ollama_use_reply_context": True,
    "ollama_models_dir": "",
    "auto_copy_reply": False,
    "auto_watch_clipboard": False,
    "hide_during_capture": True,
    "ocr_script": "auto",
    "hotkey_capture": "<ctrl>+<alt>+t",
    "hotkey_clipboard": "<ctrl>+<alt>+c",
}

def filter_language_codes(codes: list[str], query: str, name_fn) -> list[str]:
    """Filter and rank ISO language codes by exact code, prefix, or substring match.

    Matches against ISO code, English name, and localised display name.
    """
    q = (query or "").strip().lower()
    if not q:
        return list(codes)

    exact: list[tuple[str, str]] = []
    prefix: list[tuple[str, str]] = []
    substr: list[tuple[str, str]] = []

    for code in codes:
        c = code.lower()
        en_name = LANGUAGE_NAMES.get(c, c).lower()
        loc_name = (name_fn(c) or en_name).lower()
        if c == q:
            exact.append((loc_name, code))
        elif c.startswith(q) or loc_name.startswith(q) or en_name.startswith(q):
            prefix.append((loc_name, code))
        elif q in c or q in loc_name or q in en_name:
            substr.append((loc_name, code))

    exact.sort()
    prefix.sort()
    substr.sort()
    return [c for _, c in exact] + [c for _, c in prefix] + [c for _, c in substr]


THEME_TR_KEYS: dict[str, str] = {
    "Classic Light": "theme_classic_light",
    "Warm Sepia": "theme_warm_sepia",
    "Dark": "theme_dark",
}


def load_settings() -> dict:
    data = dict(DEFAULT_SETTINGS)
    if os.path.isfile(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as fp:
                loaded = json.load(fp)
            if isinstance(loaded, dict):
                data.update(loaded)
        except Exception:
            pass
    if data.get("theme") not in THEMES:
        data["theme"] = DEFAULT_SETTINGS["theme"]
    return data


def save_settings(settings: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = SETTINGS_PATH + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(settings, fp, indent=2)
        os.replace(tmp, SETTINGS_PATH)
    except Exception:
        pass


class TranslateKingApp:
    def __init__(self, root: tk.Tk, demo_mode: bool = False) -> None:
        self.root = root
        self.demo_mode = demo_mode
        self.settings = load_settings()

        # Engines (lazily initialized on background threads so startup is instant)
        self.translator = OfflineTranslator(MODELS_DIR)
        self.ollama = OllamaTranslator()
        self.ocr = OfflineOCR(script=self.settings.get("ocr_script", "auto"))
        self.hotkeys = GlobalHotkeyManager(root)

        self._loaded_ollama_model = ""
        self._warmup_seq = 0
        self._engine_switch_seq = 0
        self._ollama_models_cache: list[dict] = []

        self._ui_queue: queue.Queue = queue.Queue()
        self._incoming_seq = 0
        self._reply_seq = 0
        self._incoming_timer = None
        self._reply_timer = None
        self._clip_timer = None
        self._last_clipboard = ""
        self._suppress_internal_clip = ""
        self._suppress_incoming_event = False
        self._snip_active = False

        self.home_lang = (self.settings.get("home_lang") or "en").lower()
        supported = self.translator.get_supported_languages()
        if self.home_lang not in supported:
            self.home_lang = "en"
        self._ui_strings: dict[str, str] = load_ui_strings(self.home_lang, DATA_DIR)
        self._i18n_seq = 0

        self.detected_lang = (self.settings.get("active_lang") or "fr").lower()
        if self.detected_lang == self.home_lang:
            self.detected_lang = self._pick_fallback_detected_lang()
        self.detected_conf = 0.0
        self._lang_is_manual = False

        # Tk Variables
        self.var_pin = tk.BooleanVar(value=bool(self.settings.get("pinned", False)))
        self.var_auto_copy = tk.BooleanVar(value=bool(self.settings.get("auto_copy_reply", False)))
        self.var_watch_clip = tk.BooleanVar(value=bool(self.settings.get("auto_watch_clipboard", False)))
        self.var_hide_capture = tk.BooleanVar(value=bool(self.settings.get("hide_during_capture", True)))
        self.var_theme = tk.StringVar(value=self.settings.get("theme", "Warm Sepia"))
        self.var_script = tk.StringVar(value=self.settings.get("ocr_script", "auto"))
        self.var_home_lang = tk.StringVar(value=self.home_lang)
        eng = (self.settings.get("translation_engine") or "nmt").lower()
        if eng not in ("nmt", "ollama"):
            eng = "nmt"
        self.var_engine = tk.StringVar(value=eng)
        self.var_ollama_model = tk.StringVar(value=str(self.settings.get("ollama_model") or ""))
        self.var_ollama_auto_warmup = tk.BooleanVar(value=bool(self.settings.get("ollama_auto_warmup", True)))
        self.var_ollama_unload_exit = tk.BooleanVar(value=bool(self.settings.get("ollama_unload_on_exit", True)))
        self.var_ollama_reply_context = tk.BooleanVar(value=bool(self.settings.get("ollama_use_reply_context", True)))
        self.var_status = tk.StringVar(value=self._tr("status_ready_offline"))
        self.var_incoming_title = tk.StringVar(value="")
        self.var_home_out_title = tk.StringVar(value="")
        self.var_home_in_title = tk.StringVar(value="")
        self.var_reply_title = tk.StringVar(value="")
        self.var_lang_choice = tk.StringVar(value=self._format_lang_pill(self.detected_lang))
        self.var_lang_filter = tk.StringVar(value="")
        self._lang_filter_is_placeholder = True
        self._filtered_lang_codes: list[str] = []

        self._icon_photo = None
        self._configure_window()
        self._build_ui()
        self._apply_theme()
        self._apply_ui_language()
        self._refresh_language_choices()
        self._bind_shortcuts()

        if not self.demo_mode:
            self._register_global_hotkeys()
            self._prime_clipboard()
            self._schedule_clipboard_watch()
            if self.home_lang not in BUILTIN_UI_LANGUAGES:
                self._ensure_dynamic_ui_async(self.home_lang)
            if self.var_engine.get() == "ollama" and self.var_ollama_auto_warmup.get():
                self._startup_ollama_warmup_async()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(40, self._poll_queue)

    # ─── i18n Helpers ────────────────────────────────────────────────────────
    def _tr(self, key: str, **kwargs) -> str:
        return format_tr(self._ui_strings, key, **kwargs)

    def _lang_name(self, code: str) -> str:
        return get_localized_language_name(code, self.home_lang)

    def _theme_label(self, theme_key: str) -> str:
        return self._tr(THEME_TR_KEYS.get(theme_key, theme_key))

    def _pick_fallback_detected_lang(self) -> str:
        for cand in self.translator.get_supported_languages():
            if cand != self.home_lang:
                return cand
        return "fr" if self.home_lang != "fr" else "en"

    def _ensure_dynamic_ui_async(self, lang_code: str) -> None:
        self._i18n_seq += 1
        seq = self._i18n_seq
        self.var_status.set(self._tr("status_home_translating_ui", lang=self._lang_name(lang_code)))

        def _worker() -> None:
            translated = build_dynamic_ui_cache(lang_code, DATA_DIR, self.translator.translate)
            self._ui_queue.put(("i18n_ready", (seq, lang_code, translated)))

        threading.Thread(target=_worker, daemon=True).start()

    def set_home_language(self, code: str) -> None:
        new_home = (code or "en").lower()
        supported = self.translator.get_supported_languages()
        if new_home not in supported:
            return
        old_home = self.home_lang
        if new_home == old_home:
            return

        # Keep incoming/detected language distinct from the new home language
        if self.detected_lang == new_home:
            self.detected_lang = old_home if old_home != new_home else self._pick_fallback_detected_lang()
            self.settings["active_lang"] = self.detected_lang

        self.home_lang = new_home
        self.var_home_lang.set(new_home)
        self.settings["home_lang"] = new_home
        self._ui_strings = load_ui_strings(new_home, DATA_DIR)

        self._apply_ui_language()
        self._refresh_language_choices()
        self._persist_settings()

        # Re-translate any existing text into the new Home Language flow
        if self.txt_in.get("1.0", "end-1c").strip():
            self._queue_incoming_translation(force_lang=None)
        if self.txt_en_in.get("1.0", "end-1c").strip():
            self._queue_reply_translation()

        if new_home not in BUILTIN_UI_LANGUAGES:
            self._ensure_dynamic_ui_async(new_home)
        else:
            self.var_status.set(self._tr("status_home_changed", lang=self._lang_name(new_home)))

    def _apply_ui_language(self) -> None:
        self.root.title(self._tr("window_title"))
        self.mb_file.configure(text=self._tr("menu_file"))
        self.mb_view.configure(text=self._tr("menu_view"))
        self.mb_langs.configure(text=self._tr("menu_languages"))
        self.btn_credits.configure(text=self._tr("btn_credits"))
        self._update_engine_button_style()
        self._update_pin_button_style()
        self.btn_capture.configure(text=self._capture_button_label())
        self.lbl_detected_prefix.configure(text=self._tr("lbl_lang_detected"))
        if self._lang_filter_is_placeholder:
            self.var_lang_filter.set(self._tr("lang_filter_placeholder"))

        # Update box header buttons
        self._btn_in_paste.configure(text=self._tr("btn_paste"))
        self._btn_in_clear.configure(text=self._tr("btn_clear"))
        self._btn_home_out_copy.configure(text=self._tr("btn_copy"))
        self._btn_home_in_clear.configure(text=self._tr("btn_clear"))
        self._chk_autocopy.configure(text=self._tr("btn_autocopy"))
        self._btn_copy_reply.configure(text=self._tr("btn_copy_reply"))

        self._update_lang_headers()
        self._build_menus_refresh()

    # ─── Window Setup ────────────────────────────────────────────────────────
    def _configure_window(self) -> None:
        self.root.title(f"{APP_NAME} — Offline Screen OCR & Translator")
        self.root.minsize(560, 560)
        geom = self.settings.get("geometry", "620x760")
        try:
            self.root.geometry(geom)
        except Exception:
            self.root.geometry("620x760")

        try:
            png_path, ico_path = generate_icons(ASSETS_DIR)
            if sys.platform == "win32" and os.path.isfile(ico_path):
                self.root.iconbitmap(ico_path)
            if os.path.isfile(png_path):
                self._icon_photo = ImageTk.PhotoImage(Image.open(png_path))
                self.root.iconphoto(True, self._icon_photo)
        except Exception:
            pass

        if self.var_pin.get():
            self.root.wm_attributes("-topmost", True)

    # ─── UI Construction (Matches Wireframe) ─────────────────────────────────
    def _build_ui(self) -> None:
        self._style = ttk.Style(self.root)
        try:
            self._style.theme_use("clam")
        except Exception:
            pass

        # ── Top Bar: File | View | Languages   ...   Credits | Pin ──
        self.topbar = tk.Frame(self.root, padx=8, pady=5)
        self.topbar.pack(fill="x", side="top")

        self.top_left = tk.Frame(self.topbar)
        self.top_left.pack(side="left", fill="y")

        self.mb_file, self._menu_file = self._make_menu_button(self.top_left, "File")
        self.mb_view, self._menu_view = self._make_menu_button(self.top_left, "View")
        self.mb_langs, self._menu_langs = self._make_menu_button(self.top_left, "Languages")
        self.mb_file.pack(side="left", padx=(0, 4))
        self.mb_view.pack(side="left", padx=(0, 4))
        self.mb_langs.pack(side="left", padx=(0, 4))

        self._build_menus()

        self.top_right = tk.Frame(self.topbar)
        self.top_right.pack(side="right", fill="y")

        self.btn_engine = tk.Button(
            self.top_right,
            text=self._tr("btn_engine_nmt"),
            command=self._on_engine_button_click,
            bd=0,
            relief="flat",
            padx=9,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.btn_engine.pack(side="left", padx=(0, 6))
        self.btn_engine.bind("<Button-3>", lambda _e: self.open_llm_manager())

        self.btn_credits = tk.Button(
            self.top_right,
            text="Credits",
            command=self.open_credits,
            bd=0,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.btn_credits.pack(side="left", padx=(0, 6))

        self.btn_pin = tk.Button(
            self.top_right,
            text="📌 Pin",
            command=self.toggle_pin,
            bd=0,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.btn_pin.pack(side="left")

        self.top_divider = tk.Frame(self.root, height=1)
        self.top_divider.pack(fill="x", side="top")

        # ── Bottom Action Bar: Copy from screen | lang detected FR ──
        self.bottombar = tk.Frame(self.root, padx=12, pady=10)
        self.bottombar.pack(fill="x", side="bottom")

        self.bottom_divider = tk.Frame(self.root, height=1)
        self.bottom_divider.pack(fill="x", side="bottom")

        self.btn_capture = tk.Button(
            self.bottombar,
            text=self._capture_button_label(),
            command=self.start_screen_capture,
            bd=0,
            relief="flat",
            padx=10,
            pady=7,
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.btn_capture.pack(side="left", padx=(0, 6))

        self.lang_wrap = tk.Frame(self.bottombar)
        self.lang_wrap.pack(side="right")

        self.lbl_detected_prefix = tk.Label(
            self.lang_wrap,
            text="lang detected:",
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.lbl_detected_prefix.pack(side="left", padx=(0, 4))

        self.ent_lang_filter = tk.Entry(
            self.lang_wrap,
            textvariable=self.var_lang_filter,
            width=7,
            bd=1,
            relief="solid",
            font=(FONT_FAMILY, 8),
        )
        self.ent_lang_filter.pack(side="left", padx=(0, 4), ipady=2)
        self.ent_lang_filter.bind("<FocusIn>", self._on_lang_filter_focus_in)
        self.ent_lang_filter.bind("<FocusOut>", self._on_lang_filter_focus_out)
        self.ent_lang_filter.bind("<KeyRelease>", self._on_lang_filter_key)
        self.ent_lang_filter.bind("<Return>", self._on_lang_filter_enter)
        self.ent_lang_filter.bind("<Down>", self._on_lang_filter_down)
        self.ent_lang_filter.bind("<Escape>", self._on_lang_filter_escape)

        self.combo_lang = ttk.Combobox(
            self.lang_wrap,
            textvariable=self.var_lang_choice,
            state="readonly",
            width=14,
            height=14,
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.combo_lang.pack(side="left")
        self.combo_lang.bind("<<ComboboxSelected>>", self._on_manual_lang_selected)

        self.btn_add_lang = tk.Button(
            self.lang_wrap,
            text="+",
            width=2,
            command=self.open_language_manager,
            bd=0,
            relief="flat",
            padx=4,
            pady=3,
            cursor="hand2",
            font=(FONT_FAMILY, 10, "bold"),
        )
        self.btn_add_lang.pack(side="left", padx=(4, 0))

        # Subtle status strip right above bottom bar
        self.statusbar = tk.Frame(self.root, padx=12, pady=3)
        self.statusbar.pack(fill="x", side="bottom")
        self.lbl_status = tk.Label(
            self.statusbar,
            textvariable=self.var_status,
            anchor="w",
            font=(FONT_FAMILY, 8),
        )
        self.lbl_status.pack(side="left", fill="x", expand=True)

        # ── Main Area: 4 Stacked Boxes (PanedWindow so users can drag dividers!) ──
        self.main_wrap = tk.Frame(self.root, padx=12, pady=8)
        self.main_wrap.pack(fill="both", expand=True)

        self.paned = tk.PanedWindow(
            self.main_wrap,
            orient="vertical",
            sashwidth=6,
            sashrelief="flat",
            bd=0,
            showhandle=False,
        )
        self.paned.pack(fill="both", expand=True)

        self._boxes: list[dict] = []

        # Box 1: Detected Text (OCR lands here)
        self.frame_in, self.txt_in, self.hdr_in, btns_in = self._create_text_box(
            self.paned,
            title_var=self.var_incoming_title,
            readonly=False,
            buttons=[
                (self._tr("btn_paste"), self.paste_into_incoming),
                (self._tr("btn_clear"), self._clear_incoming),
            ],
            minsize=85,
            stretch="always",
        )
        self._btn_in_clear = btns_in[0][1]
        self._btn_in_paste = btns_in[1][1]
        self.txt_in.bind("<<Modified>>", self._on_incoming_modified)

        # Box 2: Home Language Translation
        self.frame_en_out, self.txt_en_out, self.hdr_en_out, btns_home_out = self._create_text_box(
            self.paned,
            title_var=self.var_home_out_title,
            readonly=True,
            buttons=[
                (
                    self._tr("btn_copy"),
                    lambda: self._copy_widget_text(
                        self.txt_en_out,
                        self._tr("status_home_out_copied", lang=self._lang_name(self.home_lang)),
                    ),
                ),
            ],
            minsize=85,
            stretch="always",
        )
        self._btn_home_out_copy = btns_home_out[0][1]

        # Box 3: Home Language Response (user types here)
        self.frame_en_in, self.txt_en_in, self.hdr_en_in, btns_home_in = self._create_text_box(
            self.paned,
            title_var=self.var_home_in_title,
            readonly=False,
            buttons=[
                (self._tr("btn_clear"), self._clear_reply),
            ],
            minsize=85,
            stretch="always",
        )
        self._btn_home_in_clear = btns_home_in[0][1]
        self.txt_en_in.bind("<<Modified>>", self._on_reply_modified)

        # Box 4: Translated Reply (automatically follows detected language!)
        self.frame_reply_out, self.txt_reply_out, self.hdr_reply_out, btns_reply = self._create_text_box(
            self.paned,
            title_var=self.var_reply_title,
            readonly=True,
            buttons=[],
            minsize=90,
            stretch="always",
            include_autocopy=True,
            primary_copy=(
                self._tr("btn_copy_reply"),
                lambda: self._copy_widget_text(self.txt_reply_out, self._tr("status_reply_copied")),
            ),
        )
        self._btn_copy_reply = btns_reply[0][1]
        self._chk_autocopy = btns_reply[1][1]

        self.root.update_idletasks()
        for f in (self.frame_in, self.frame_en_out, self.frame_en_in, self.frame_reply_out):
            self.paned.paneconfigure(f, stretch="always", minsize=80)

    def _make_menu_button(self, parent: tk.Widget, label: str) -> tuple[tk.Menubutton, tk.Menu]:
        mb_widget = tk.Menubutton(
            parent,
            text=label,
            bd=0,
            relief="flat",
            padx=9,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 9),
        )
        menu = tk.Menu(mb_widget, tearoff=0)
        mb_widget.configure(menu=menu)
        return mb_widget, menu

    def _build_menus(self) -> None:
        # File menu
        m_file = self._menu_file
        m_file.add_command(
            label=f"{self._tr('file_copy_screen')}\t{format_hotkey_label(self.settings.get('hotkey_capture', ''))}",
            command=self.start_screen_capture,
        )
        m_file.add_command(
            label=f"{self._tr('file_translate_clip')}\t{format_hotkey_label(self.settings.get('hotkey_clipboard', ''))}",
            command=self.translate_clipboard_now,
        )
        m_file.add_checkbutton(
            label=self._tr("file_watch_clip"),
            variable=self.var_watch_clip,
            command=self._on_watch_clip_toggle,
        )
        m_file.add_separator()
        m_file.add_command(label=self._tr("file_swap_reply"), command=self._swap_reply_to_top)
        m_file.add_command(label=self._tr("file_clear_all"), command=self._clear_all)
        m_file.add_separator()
        m_file.add_command(label=self._tr("file_settings"), command=self.open_settings)
        m_file.add_separator()
        m_file.add_command(label=self._tr("file_exit"), command=self._on_close)

        # View menu
        m_view = self._menu_view
        theme_menu = tk.Menu(m_view, tearoff=0)
        for name in THEMES:
            theme_menu.add_radiobutton(
                label=self._theme_label(name),
                variable=self.var_theme,
                value=name,
                command=self._on_theme_change,
            )
        m_view.add_cascade(label=self._tr("view_theme"), menu=theme_menu)
        m_view.add_separator()
        m_view.add_command(label=self._tr("view_font_larger"), command=lambda: self._adjust_font(1))
        m_view.add_command(label=self._tr("view_font_smaller"), command=lambda: self._adjust_font(-1))
        m_view.add_separator()
        m_view.add_checkbutton(
            label=self._tr("view_auto_copy"),
            variable=self.var_auto_copy,
            command=self._persist_settings,
        )
        m_view.add_checkbutton(
            label=self._tr("view_hide_capture"),
            variable=self.var_hide_capture,
            command=self._persist_settings,
        )
        m_view.add_checkbutton(
            label=self._tr("view_pin_top"),
            variable=self.var_pin,
            command=self._sync_pin_state,
        )
        m_view.add_separator()
        m_view.add_checkbutton(
            label=self._tr("view_reply_context"),
            variable=self.var_ollama_reply_context,
            command=self._persist_settings,
        )

        # Languages menu
        self._rebuild_languages_menu()

    def _rebuild_languages_menu(self) -> None:
        m_langs = self._menu_langs
        m_langs.delete(0, "end")

        # Home Language (My Language) submenu
        home_menu = tk.Menu(m_langs, tearoff=0)
        for code in self.translator.get_supported_languages():
            native = get_native_language_name(code)
            local = self._lang_name(code)
            label = f"{native} ({code.upper()})" if native.lower() == local.lower() else f"{native} — {local} ({code.upper()})"
            home_menu.add_radiobutton(
                label=label,
                variable=self.var_home_lang,
                value=code,
                command=lambda c=code: self.set_home_language(c),
            )
        m_langs.add_cascade(label=self._tr("langs_home_menu"), menu=home_menu)
        m_langs.add_separator()

        targets = [c for c in self.translator.get_supported_languages() if c != self.home_lang]
        for code in targets:
            m_langs.add_command(
                label=f"{self._lang_name(code)} ({code.upper()})",
                command=lambda c=code: self._set_target_language(c, manual=True),
            )
        if targets:
            m_langs.add_separator()

        script_menu = tk.Menu(m_langs, tearoff=0)
        for key, label in SCRIPT_OPTIONS.items():
            script_menu.add_radiobutton(
                label=label,
                variable=self.var_script,
                value=key,
                command=self._on_script_change,
            )
        m_langs.add_cascade(label=self._tr("langs_ocr_script"), menu=script_menu)
        m_langs.add_separator()

        engine_menu = tk.Menu(m_langs, tearoff=0)
        engine_menu.add_radiobutton(
            label=self._tr("engine_nmt_label"),
            variable=self.var_engine,
            value="nmt",
            command=lambda: self.set_translation_engine("nmt"),
        )
        engine_menu.add_radiobutton(
            label=self._tr("engine_llm_label"),
            variable=self.var_engine,
            value="ollama",
            command=lambda: self.set_translation_engine("ollama"),
        )
        m_langs.add_cascade(label=self._tr("langs_engine_menu"), menu=engine_menu)
        m_langs.add_command(label=self._tr("langs_llm_manager"), command=self.open_llm_manager)
        m_langs.add_command(label=self._tr("langs_manage"), command=self.open_language_manager)

    def _create_text_box(
        self,
        parent: tk.PanedWindow,
        title_text: str | None = None,
        title_var: tk.StringVar | None = None,
        readonly: bool = False,
        buttons: list[tuple[str, callable]] | None = None,
        minsize: int = 85,
        stretch: str = "always",
        include_autocopy: bool = False,
        primary_copy: tuple[str, callable] | None = None,
    ):
        outer = tk.Frame(parent, bd=1, relief="solid")
        parent.add(outer, minsize=minsize, stretch=stretch)

        hdr = tk.Frame(outer, padx=10, pady=5)
        hdr.pack(fill="x", side="top")

        lbl = tk.Label(
            hdr,
            text=title_text or "",
            textvariable=title_var if title_var is not None else "",
            font=(FONT_FAMILY, 9, "bold"),
            anchor="w",
        )
        if title_var is not None:
            lbl.configure(text="")
        lbl.pack(side="left")

        btn_widgets = []
        if primary_copy is not None:
            ptext, pcmd = primary_copy
            pbtn = tk.Button(
                hdr,
                text=ptext,
                command=pcmd,
                bd=0,
                relief="flat",
                padx=9,
                pady=2,
                cursor="hand2",
                font=(FONT_FAMILY, 8, "bold"),
            )
            pbtn.pack(side="right", padx=(6, 0))
            btn_widgets.append(("primary", pbtn))

        if include_autocopy:
            chk = tk.Checkbutton(
                hdr,
                text="Auto-copy",
                variable=self.var_auto_copy,
                command=self._persist_settings,
                bd=0,
                highlightthickness=0,
                font=(FONT_FAMILY, 8),
                cursor="hand2",
            )
            chk.pack(side="right", padx=(6, 0))
            btn_widgets.append(("check", chk))

        for btext, bcmd in reversed(buttons or []):
            btn = tk.Button(
                hdr,
                text=btext,
                command=bcmd,
                bd=0,
                relief="flat",
                padx=8,
                pady=2,
                cursor="hand2",
                font=(FONT_FAMILY, 8),
            )
            btn.pack(side="right", padx=(4, 0))
            btn_widgets.append(("normal", btn))

        body = tk.Frame(outer)
        body.pack(fill="both", expand=True)

        scroll = ttk.Scrollbar(body, orient="vertical")
        txt = tk.Text(
            body,
            wrap="word",
            bd=0,
            highlightthickness=0,
            padx=10,
            pady=8,
            undo=True,
            yscrollcommand=scroll.set,
            font=(FONT_FAMILY, int(self.settings.get("font_size", 12))),
        )
        scroll.configure(command=txt.yview)
        scroll.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)

        if readonly:
            txt.configure(state="disabled")

        self._boxes.append(
            {
                "outer": outer,
                "hdr": hdr,
                "lbl": lbl,
                "txt": txt,
                "readonly": readonly,
                "buttons": btn_widgets,
            }
        )
        return outer, txt, hdr, btn_widgets

    # ─── Theming ─────────────────────────────────────────────────────────────
    def _current_theme(self) -> dict[str, str]:
        return THEMES.get(self.var_theme.get(), THEMES["Warm Sepia"])

    def _apply_theme(self) -> None:
        t = self._current_theme()
        self.root.configure(bg=t["bg"])
        self.main_wrap.configure(bg=t["bg"])
        self.paned.configure(bg=t["sash"])
        self.topbar.configure(bg=t["bar"])
        self.top_left.configure(bg=t["bar"])
        self.top_right.configure(bg=t["bar"])
        self.top_divider.configure(bg=t["border"])
        self.bottombar.configure(bg=t["bar"])
        self.bottom_divider.configure(bg=t["border"])
        self.lang_wrap.configure(bg=t["bar"])
        self.statusbar.configure(bg=t["bg"])
        self.lbl_status.configure(bg=t["bg"], fg=t["fg_muted"])
        self.lbl_detected_prefix.configure(bg=t["bar"], fg=t["fg_muted"])

        for mbw, menu in (
            (self.mb_file, self._menu_file),
            (self.mb_view, self._menu_view),
            (self.mb_langs, self._menu_langs),
        ):
            mbw.configure(
                bg=t["bar"],
                fg=t["fg"],
                activebackground=t["btn_hover"],
                activeforeground=t["fg"],
            )
            menu.configure(
                bg=t["panel"],
                fg=t["fg"],
                activebackground=t["accent"],
                activeforeground=t["accent_fg"],
            )

        self.btn_credits.configure(
            bg=t["btn_bg"],
            fg=t["btn_fg"],
            activebackground=t["btn_hover"],
            activeforeground=t["btn_fg"],
        )
        self._update_engine_button_style()
        self._update_pin_button_style()

        self.btn_capture.configure(
            bg=t["accent"],
            fg=t["accent_fg"],
            activebackground=t["accent_hover"],
            activeforeground=t["accent_fg"],
        )
        self.btn_add_lang.configure(
            bg=t["btn_bg"],
            fg=t["btn_fg"],
            activebackground=t["btn_hover"],
            activeforeground=t["btn_fg"],
        )
        self.ent_lang_filter.configure(
            bg=t["panel"],
            fg=t["fg_muted"] if self._lang_filter_is_placeholder else t["fg"],
            insertbackground=t["accent"],
            highlightthickness=0,
            highlightbackground=t["border"],
        )

        # ttk styling
        self._style.configure(
            "TCombobox",
            fieldbackground=t["panel"],
            background=t["btn_bg"],
            foreground=t["fg"],
            bordercolor=t["border"],
            arrowcolor=t["fg"],
        )
        self._style.map(
            "TCombobox",
            fieldbackground=[("readonly", t["panel"])],
            foreground=[("readonly", t["fg"])],
            selectbackground=[("readonly", t["panel"])],
            selectforeground=[("readonly", t["fg"])],
        )

        fsize = int(self.settings.get("font_size", 12))
        for b in self._boxes:
            b["outer"].configure(bg=t["border"], highlightbackground=t["border"])
            b["hdr"].configure(bg=t["bar"])
            b["lbl"].configure(bg=t["bar"], fg=t["fg"])
            b["txt"].configure(
                bg=t["text_bg_ro"] if b["readonly"] else t["text_bg"],
                fg=t["fg"],
                insertbackground=t["accent"],
                selectbackground=t["select_bg"],
                selectforeground=t["select_fg"],
                font=(FONT_FAMILY, fsize),
            )
            for kind, w in b["buttons"]:
                if kind == "primary":
                    w.configure(
                        bg=t["accent"],
                        fg=t["accent_fg"],
                        activebackground=t["accent_hover"],
                        activeforeground=t["accent_fg"],
                    )
                elif kind == "check":
                    w.configure(
                        bg=t["bar"],
                        fg=t["fg_muted"],
                        activebackground=t["bar"],
                        activeforeground=t["fg"],
                        selectcolor=t["panel"],
                    )
                else:
                    w.configure(
                        bg=t["btn_bg"],
                        fg=t["btn_fg"],
                        activebackground=t["btn_hover"],
                        activeforeground=t["btn_fg"],
                    )

    def _update_engine_button_style(self) -> None:
        t = self._current_theme()
        if self.var_engine.get() == "ollama":
            self.btn_engine.configure(
                text=self._tr("btn_engine_llm"),
                bg=t["badge_bg"],
                fg=t["badge_fg"],
                activebackground=t["accent"],
                activeforeground=t["accent_fg"],
            )
        else:
            self.btn_engine.configure(
                text=self._tr("btn_engine_nmt"),
                bg=t["btn_bg"],
                fg=t["btn_fg"],
                activebackground=t["btn_hover"],
                activeforeground=t["btn_fg"],
            )

    def _on_engine_button_click(self) -> None:
        next_engine = "nmt" if self.var_engine.get() == "ollama" else "ollama"
        self.set_translation_engine(next_engine, open_setup_if_unavailable=True)

    def _unload_loaded_ollama_async(self, model_name: str, notify: bool = False) -> None:
        name = (model_name or "").strip()
        if not name:
            return
        if self._loaded_ollama_model == name:
            self._loaded_ollama_model = ""

        def _worker() -> None:
            ok = self.ollama.unload_model(name, timeout=3.0)
            if notify and ok:
                self._ui_queue.put(("llm_unloaded", name))

        threading.Thread(target=_worker, daemon=True).start()

    def _warmup_ollama_async(self, model_name: str | None = None) -> None:
        model = (model_name if model_name is not None else self.var_ollama_model.get()).strip()
        if not model:
            return
        self._warmup_seq += 1
        seq = self._warmup_seq
        keep_alive = str(self.settings.get("ollama_keep_alive") or "10m")
        self.var_status.set(self._tr("status_llm_warming", model=model))

        def _worker() -> None:
            ok, elapsed_ms, err = self.ollama.warm_up(model, keep_alive=keep_alive)
            vram_gb = 0.0
            if ok:
                for rm in self.ollama.get_running_models():
                    if rm["name"].lower() == model.lower():
                        vram_gb = rm["size_vram_gb"]
                        break
            self._ui_queue.put(("llm_warmup_done", (seq, model, ok, elapsed_ms, vram_gb, err)))

        threading.Thread(target=_worker, daemon=True).start()

    def _startup_ollama_warmup_async(self) -> None:
        def _worker() -> None:
            status = self.ollama.get_status(timeout=1.5)
            if status["state"] != "connected":
                self._ui_queue.put(("llm_unavailable_silent", status["state"]))
                return
            try:
                models = self.ollama.list_models(include_experimental=True)
            except Exception:
                models = []
            if not models:
                return
            self._ollama_models_cache = models
            chosen = self.var_ollama_model.get().strip()
            names = {m["name"] for m in models}
            if not chosen or chosen not in names:
                chosen = self.ollama.pick_default_model(models)
            if chosen:
                self._ui_queue.put(("llm_autoselect_and_warm", chosen))

        threading.Thread(target=_worker, daemon=True).start()

    def set_ollama_model(self, model_name: str, warm_now: bool = True) -> None:
        new_model = (model_name or "").strip()
        old_model = self.var_ollama_model.get().strip()
        if not new_model:
            return
        self.var_ollama_model.set(new_model)
        self.settings["ollama_model"] = new_model
        self._persist_settings()
        if old_model and old_model != new_model and self._loaded_ollama_model == old_model:
            self._unload_loaded_ollama_async(old_model, notify=False)
        if warm_now and self.var_engine.get() == "ollama" and self.var_ollama_auto_warmup.get():
            self._warmup_ollama_async(new_model)
        if self.var_engine.get() == "ollama":
            if self.txt_in.get("1.0", "end-1c").strip():
                self._queue_incoming_translation(force_lang=None)
            if self.txt_en_in.get("1.0", "end-1c").strip():
                self._queue_reply_translation()

    def set_translation_engine(self, engine: str, open_setup_if_unavailable: bool = False) -> None:
        target = (engine or "nmt").lower()
        if target not in ("nmt", "ollama"):
            target = "nmt"

        if target == "nmt":
            self.var_engine.set("nmt")
            self.settings["translation_engine"] = "nmt"
            self._update_engine_button_style()
            self._refresh_language_choices()
            self._persist_settings()
            if self._loaded_ollama_model:
                self._unload_loaded_ollama_async(self._loaded_ollama_model, notify=True)
            else:
                self.var_status.set(self._tr("status_ready_offline"))
            return

        # Switching to Local AI (Ollama): probe availability off the UI thread
        self._engine_switch_seq += 1
        seq = self._engine_switch_seq
        self.var_status.set(self._tr("status_llm_warming", model=self.var_ollama_model.get() or "Ollama"))

        def _probe() -> None:
            status = self.ollama.get_status(timeout=1.5)
            models: list[dict] = []
            if status["state"] == "connected":
                try:
                    models = self.ollama.list_models(include_experimental=True)
                except Exception:
                    models = []
            self._ui_queue.put(("llm_engine_probe", (seq, status, models, open_setup_if_unavailable)))

        threading.Thread(target=_probe, daemon=True).start()

    def _update_pin_button_style(self) -> None:
        t = self._current_theme()
        if self.var_pin.get():
            self.btn_pin.configure(
                text=self._tr("btn_pinned"),
                bg=t["pin_bg"],
                fg=t["pin_fg"],
                activebackground=t["pin_bg"],
                activeforeground=t["pin_fg"],
            )
        else:
            self.btn_pin.configure(
                text=self._tr("btn_pin"),
                bg=t["btn_bg"],
                fg=t["btn_fg"],
                activebackground=t["btn_hover"],
                activeforeground=t["btn_fg"],
            )

    def _on_theme_change(self) -> None:
        self.settings["theme"] = self.var_theme.get()
        self._apply_theme()
        self._persist_settings()

    def _adjust_font(self, delta: int) -> None:
        new_size = max(9, min(22, int(self.settings.get("font_size", 12)) + delta))
        self.settings["font_size"] = new_size
        self._apply_theme()
        self._persist_settings()

    # ─── Pin & Shortcuts ─────────────────────────────────────────────────────
    def toggle_pin(self) -> None:
        self.var_pin.set(not self.var_pin.get())
        self._sync_pin_state()

    def _sync_pin_state(self) -> None:
        pinned = bool(self.var_pin.get())
        self.root.wm_attributes("-topmost", pinned)
        self.settings["pinned"] = pinned
        self._update_pin_button_style()
        self._persist_settings()
        self.var_status.set(self._tr("status_pinned") if pinned else self._tr("status_unpinned"))

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-Shift-S>", lambda e: self.start_screen_capture())
        self.root.bind("<Control-plus>", lambda e: self._adjust_font(1))
        self.root.bind("<Control-minus>", lambda e: self._adjust_font(-1))

    def _capture_button_label(self) -> str:
        return self._tr("btn_capture")

    def _register_global_hotkeys(self) -> None:
        bindings = {}
        hk_cap = (self.settings.get("hotkey_capture") or "").strip()
        hk_clip = (self.settings.get("hotkey_clipboard") or "").strip()
        if hk_cap:
            bindings[hk_cap] = self.start_screen_capture
        if hk_clip:
            bindings[hk_clip] = self.translate_clipboard_now
        ok = self.hotkeys.start(bindings)
        self.btn_capture.configure(text=self._capture_button_label())
        if not ok:
            self.var_status.set(self._tr("status_hotkey_unavailable", error=self.hotkeys.last_error))
        elif hk_cap:
            self.var_status.set(self._tr("status_ready_hotkey", hotkey=format_hotkey_label(hk_cap)))

    # ─── Language Labels & Selection ─────────────────────────────────────────
    def _format_lang_pill(self, code: str) -> str:
        c = (code or "fr").lower()
        return f"{c.upper()} — {self._lang_name(c)}"

    def _update_lang_headers(self) -> None:
        code = self.detected_lang or self._pick_fallback_detected_lang()
        name = self._lang_name(code)
        home_name = self._lang_name(self.home_lang)
        self.var_incoming_title.set(self._tr("box_incoming_title", lang=name))
        self.var_home_out_title.set(self._tr("box_home_out_title", lang=home_name))
        self.var_home_in_title.set(self._tr("box_home_in_title", lang=home_name))
        self.var_reply_title.set(self._tr("box_reply_title", lang=name))
        self.var_lang_choice.set(self._format_lang_pill(code))

    def _get_target_language_codes(self) -> list[str]:
        if self.var_engine.get() == "ollama":
            codes = [c for c in get_all_ai_languages() if c != self.home_lang]
            codes.sort(key=lambda c: self._lang_name(c).lower())
            return codes
        targets = [c for c in self.translator.get_supported_languages() if c != self.home_lang]
        return targets or [self._pick_fallback_detected_lang()]

    def _get_active_lang_filter_query(self) -> str:
        if self._lang_filter_is_placeholder:
            return ""
        return self.var_lang_filter.get().strip()

    def _reset_lang_filter(self, restore_focus: bool = False) -> None:
        self._lang_filter_is_placeholder = True
        self.var_lang_filter.set(self._tr("lang_filter_placeholder"))
        t = self._current_theme()
        self.ent_lang_filter.configure(fg=t["fg_muted"])
        if restore_focus:
            self.root.focus_set()
        self._refresh_language_choices(keep_filter=False)

    def _on_lang_filter_focus_in(self, _event=None) -> None:
        if self._lang_filter_is_placeholder:
            self._lang_filter_is_placeholder = False
            self.var_lang_filter.set("")
            t = self._current_theme()
            self.ent_lang_filter.configure(fg=t["fg"])

    def _on_lang_filter_focus_out(self, _event=None) -> None:
        if not self.var_lang_filter.get().strip():
            self._lang_filter_is_placeholder = True
            self.var_lang_filter.set(self._tr("lang_filter_placeholder"))
            t = self._current_theme()
            self.ent_lang_filter.configure(fg=t["fg_muted"])
            self._refresh_language_choices(keep_filter=False)

    def _apply_lang_filter(self, update_status: bool = True) -> None:
        query = self._get_active_lang_filter_query()
        all_codes = self._get_target_language_codes()
        if not query:
            self._filtered_lang_codes = list(all_codes)
            values = [self._format_lang_pill(c) for c in all_codes]
            if self.detected_lang not in all_codes:
                values.insert(0, self._format_lang_pill(self.detected_lang))
            self.combo_lang.configure(values=values)
            return

        matches = filter_language_codes(all_codes, query, self._lang_name)
        self._filtered_lang_codes = matches
        if matches:
            self.combo_lang.configure(values=[self._format_lang_pill(c) for c in matches])
            self.var_lang_choice.set(self._format_lang_pill(matches[0]))
            if update_status:
                self.var_status.set(
                    self._tr(
                        "status_lang_filter_matches",
                        count=len(matches),
                        query=query,
                        top=self._lang_name(matches[0]),
                    )
                )
        else:
            self.combo_lang.configure(values=[])
            if update_status:
                self.var_status.set(self._tr("status_lang_filter_none", query=query))

    def _on_lang_filter_key(self, event=None) -> None:
        if event is not None and event.keysym in ("Return", "Escape", "Down", "Up", "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"):
            return
        self._lang_filter_is_placeholder = False
        self._apply_lang_filter(update_status=True)

    def _on_lang_filter_enter(self, _event=None) -> None:
        if self._filtered_lang_codes:
            top_code = self._filtered_lang_codes[0]
            self._reset_lang_filter(restore_focus=True)
            self._set_target_language(top_code, manual=True)

    def _on_lang_filter_down(self, _event=None) -> None:
        if not self._filtered_lang_codes:
            return
        self.combo_lang.focus_set()
        try:
            self.combo_lang.event_generate("<Down>")
        except Exception:
            pass

    def _on_lang_filter_escape(self, _event=None) -> None:
        self._reset_lang_filter(restore_focus=True)
        self.var_status.set(self._tr("status_ready"))

    def _refresh_language_choices(self, keep_filter: bool = True) -> None:
        if keep_filter and self._get_active_lang_filter_query():
            self._apply_lang_filter(update_status=False)
            self._rebuild_languages_menu()
            return
        targets = self._get_target_language_codes()
        self._filtered_lang_codes = list(targets)
        values = [self._format_lang_pill(c) for c in targets]
        if self.detected_lang not in targets:
            values.insert(0, self._format_lang_pill(self.detected_lang))
        self.combo_lang.configure(values=values)
        self._update_lang_headers()
        self._rebuild_languages_menu()

    def _on_manual_lang_selected(self, _event=None) -> None:
        choice = self.var_lang_choice.get()
        if not choice:
            return
        code = choice.split("—", 1)[0].strip().lower()
        if self._get_active_lang_filter_query():
            self._reset_lang_filter(restore_focus=False)
        self._set_target_language(code, manual=True)

    def _set_target_language(self, code: str, manual: bool = False) -> None:
        chosen = (code or self._pick_fallback_detected_lang()).lower()
        if chosen == self.home_lang:
            return
        self.detected_lang = chosen
        self._lang_is_manual = manual
        self.settings["active_lang"] = self.detected_lang
        self._update_lang_headers()
        self._persist_settings()
        # Re-translate reply immediately into the chosen language
        if self.txt_en_in.get("1.0", "end-1c").strip():
            self._queue_reply_translation()
        if manual and self.txt_in.get("1.0", "end-1c").strip():
            self._queue_incoming_translation(force_lang=self.detected_lang)

    def _on_script_change(self) -> None:
        script = self.var_script.get()
        self.settings["ocr_script"] = script
        self.ocr.set_script(script)
        self._persist_settings()
        self.var_status.set(self._tr("status_script_set", script=SCRIPT_OPTIONS.get(script, script)))

    # ─── Text Box Helpers ────────────────────────────────────────────────────
    @staticmethod
    def _set_readonly_text(widget: tk.Text, value: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        if value:
            widget.insert("1.0", value)
        widget.configure(state="disabled")

    def _set_incoming_text(self, value: str, trigger_translate: bool = True, allow_auto_detect: bool = True) -> None:
        self._suppress_incoming_event = True
        try:
            self.txt_in.delete("1.0", "end")
            if value:
                self.txt_in.insert("1.0", value)
            self.txt_in.edit_modified(False)
        finally:
            self._suppress_incoming_event = False
        if trigger_translate:
            self._lang_is_manual = not allow_auto_detect
            self._queue_incoming_translation(force_lang=None if allow_auto_detect else self.detected_lang)

    def _clear_incoming(self) -> None:
        self._set_incoming_text("", trigger_translate=False)
        self._set_readonly_text(self.txt_en_out, "")
        self.var_status.set(self._tr("status_ready"))

    def _clear_reply(self) -> None:
        self.txt_en_in.delete("1.0", "end")
        self.txt_en_in.edit_modified(False)
        self._set_readonly_text(self.txt_reply_out, "")
        self.var_status.set(self._tr("status_ready"))

    def _clear_all(self) -> None:
        self._clear_incoming()
        self._clear_reply()

    def _swap_reply_to_top(self) -> None:
        reply = self.txt_reply_out.get("1.0", "end-1c").strip()
        if reply:
            self._set_incoming_text(reply, trigger_translate=True, allow_auto_detect=True)

    def _copy_widget_text(self, widget: tk.Text, notice: str) -> None:
        value = widget.get("1.0", "end-1c").strip()
        if not value:
            return
        self._suppress_internal_clip = value
        self.root.clipboard_clear()
        self.root.clipboard_append(value)
        self.root.update_idletasks()
        self.var_status.set(notice)

    # ─── Clipboard Handling ──────────────────────────────────────────────────
    def _prime_clipboard(self) -> None:
        try:
            self._last_clipboard = self.root.clipboard_get()
        except Exception:
            self._last_clipboard = ""

    def _on_watch_clip_toggle(self) -> None:
        self.settings["auto_watch_clipboard"] = bool(self.var_watch_clip.get())
        self._persist_settings()
        self._prime_clipboard()
        self.var_status.set(
            self._tr("status_watch_on") if self.var_watch_clip.get() else self._tr("status_watch_off")
        )

    def _schedule_clipboard_watch(self) -> None:
        if self.var_watch_clip.get():
            try:
                cur = self.root.clipboard_get()
            except Exception:
                cur = ""
            if cur and cur != self._last_clipboard:
                self._last_clipboard = cur
                if cur.strip() != self._suppress_internal_clip.strip():
                    self._set_incoming_text(cur.strip(), trigger_translate=True, allow_auto_detect=True)
        self._clip_timer = self.root.after(700, self._schedule_clipboard_watch)

    def paste_into_incoming(self) -> None:
        self.translate_clipboard_now()

    def translate_clipboard_now(self) -> None:
        try:
            text = self.root.clipboard_get().strip()
        except Exception:
            text = ""
        if not text:
            self.var_status.set(self._tr("status_clip_empty"))
            return
        self._last_clipboard = text
        self._set_incoming_text(text, trigger_translate=True, allow_auto_detect=True)
        self.root.deiconify()
        self.root.lift()

    # ─── Screen Capture & OCR Flow ───────────────────────────────────────────
    def start_screen_capture(self) -> None:
        if self._snip_active:
            return
        self._snip_active = True
        self.var_status.set(self._tr("status_select_region"))
        t = self._current_theme()
        overlay = ScreenSnipOverlay(
            self.root,
            on_captured=self._on_screen_captured,
            on_cancelled=self._on_screen_cancelled,
            hide_parent=bool(self.var_hide_capture.get()),
            accent_color=t["accent"],
            hint_text=self._tr("snip_hint"),
        )
        overlay.start()

    def _on_screen_cancelled(self) -> None:
        self._snip_active = False
        self.var_status.set(self._tr("status_capture_cancelled"))

    def _on_screen_captured(self, crop: Image.Image) -> None:
        self._snip_active = False
        self.var_status.set(self._tr("status_ocr_reading"))
        self.root.update_idletasks()

        def _worker() -> None:
            try:
                text, conf = self.ocr.extract_text(crop)
                self._ui_queue.put(("ocr_done", (text, conf)))
            except Exception as exc:
                self._ui_queue.put(("ocr_error", str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    # ─── Debounced Live Translation ──────────────────────────────────────────
    def _on_incoming_modified(self, _event=None) -> None:
        if not self.txt_in.edit_modified():
            return
        self.txt_in.edit_modified(False)
        if self._suppress_incoming_event:
            return
        self._lang_is_manual = False
        if self._incoming_timer is not None:
            self.root.after_cancel(self._incoming_timer)
        self._incoming_timer = self.root.after(260, self._queue_incoming_translation)

    def _on_reply_modified(self, _event=None) -> None:
        if not self.txt_en_in.edit_modified():
            return
        self.txt_en_in.edit_modified(False)
        if self._reply_timer is not None:
            self.root.after_cancel(self._reply_timer)
        self._reply_timer = self.root.after(220, self._queue_reply_translation)

    def _queue_incoming_translation(self, force_lang: str | None = None) -> None:
        text = self.txt_in.get("1.0", "end-1c").strip()
        if not text:
            self._set_readonly_text(self.txt_en_out, "")
            return
        home = self.home_lang
        use_llm = self.var_engine.get() == "ollama"
        llm_model = self.var_ollama_model.get().strip()
        keep_alive = str(self.settings.get("ollama_keep_alive") or "10m")
        self._incoming_seq += 1
        seq = self._incoming_seq
        self.var_status.set(self._tr("status_detecting"))

        def _worker() -> None:
            try:
                if force_lang:
                    lang_code, conf = force_lang, 1.0
                else:
                    lang_code, conf = self.translator.detect_language(text, allow_english=True)
                    if not lang_code:
                        lang_code = self.detected_lang or self._pick_fallback_detected_lang()

                if lang_code == home:
                    # Already in the user's Home Language — show as-is without wasting a translation pass
                    self._ui_queue.put(("incoming_done", (seq, home, conf, text, 0, home, "none", "")))
                    return

                if use_llm and llm_model:
                    try:
                        translated, elapsed_ms = self.ollama.translate(
                            text, lang_code, home, model=llm_model, keep_alive=keep_alive
                        )
                        self._loaded_ollama_model = llm_model
                        self._ui_queue.put(("incoming_done", (seq, lang_code, conf, translated, elapsed_ms, home, "ollama", llm_model)))
                        return
                    except Exception:
                        if self.translator.has_pair(lang_code, home):
                            translated, elapsed_ms = self.translator.translate(text, lang_code, home)
                            self._ui_queue.put(("incoming_done", (seq, lang_code, conf, translated, elapsed_ms, home, "fallback", llm_model)))
                            return
                        raise

                translated, elapsed_ms = self.translator.translate(text, lang_code, home)
                self._ui_queue.put(("incoming_done", (seq, lang_code, conf, translated, elapsed_ms, home, "nmt", "")))
            except MissingLanguagePackError as exc:
                missing_code = exc.from_code if exc.from_code != "en" else exc.to_code
                self._ui_queue.put(("incoming_missing", (seq, missing_code, str(exc))))
            except Exception as exc:
                self._ui_queue.put(("incoming_error", (seq, str(exc))))

        threading.Thread(target=_worker, daemon=True).start()

    def _queue_reply_translation(self) -> None:
        text = self.txt_en_in.get("1.0", "end-1c").strip()
        if not text:
            self._set_readonly_text(self.txt_reply_out, "")
            return
        home = self.home_lang
        target = self.detected_lang if (self.detected_lang and self.detected_lang != home) else self._pick_fallback_detected_lang()
        use_llm = self.var_engine.get() == "ollama"
        llm_model = self.var_ollama_model.get().strip()
        keep_alive = str(self.settings.get("ollama_keep_alive") or "10m")
        context_in = self.txt_in.get("1.0", "end-1c").strip() if self.var_ollama_reply_context.get() else ""
        self._reply_seq += 1
        seq = self._reply_seq
        self.var_status.set(self._tr("status_translating_reply", lang=self._lang_name(target)))

        def _worker() -> None:
            try:
                if use_llm and llm_model:
                    try:
                        translated, elapsed_ms = self.ollama.translate(
                            text,
                            home,
                            target,
                            model=llm_model,
                            keep_alive=keep_alive,
                            context_incoming=context_in,
                        )
                        self._loaded_ollama_model = llm_model
                        self._ui_queue.put(("reply_done", (seq, home, target, translated, elapsed_ms, "ollama", llm_model)))
                        return
                    except Exception:
                        if self.translator.has_pair(home, target):
                            translated, elapsed_ms = self.translator.translate(text, home, target)
                            self._ui_queue.put(("reply_done", (seq, home, target, translated, elapsed_ms, "fallback", llm_model)))
                            return
                        raise

                translated, elapsed_ms = self.translator.translate(text, home, target)
                self._ui_queue.put(("reply_done", (seq, home, target, translated, elapsed_ms, "nmt", "")))
            except MissingLanguagePackError as exc:
                self._ui_queue.put(("reply_error", (seq, str(exc))))
            except Exception as exc:
                self._ui_queue.put(("reply_error", (seq, str(exc))))

        threading.Thread(target=_worker, daemon=True).start()

    # ─── Background Queue Consumer ───────────────────────────────────────────
    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "ocr_done":
                    text, conf = payload
                    if not text:
                        self.var_status.set(self._tr("status_ocr_empty"))
                    else:
                        self._set_incoming_text(text, trigger_translate=True, allow_auto_detect=True)
                        self.var_status.set(self._tr("status_ocr_captured", pct=int(round(conf * 100))))
                elif kind == "ocr_error":
                    self.var_status.set(self._tr("status_ocr_error", error=payload))
                elif kind == "i18n_ready":
                    seq, lang_code, translated = payload
                    if seq == self._i18n_seq and lang_code == self.home_lang:
                        self._ui_strings = translated
                        self._apply_ui_language()
                        self._refresh_language_choices()
                        self.var_status.set(self._tr("status_home_changed", lang=self._lang_name(lang_code)))
                elif kind == "llm_autoselect_and_warm":
                    chosen = payload
                    self.var_ollama_model.set(chosen)
                    self.settings["ollama_model"] = chosen
                    self._persist_settings()
                    self._warmup_ollama_async(chosen)
                elif kind == "llm_unavailable_silent":
                    self.var_status.set(self._tr("status_llm_not_ready"))
                elif kind == "llm_engine_probe":
                    seq, status, models, open_setup = payload
                    if seq != self._engine_switch_seq:
                        continue
                    self._ollama_models_cache = models
                    if status["state"] != "connected" or not models:
                        self.var_engine.set("nmt")
                        self.settings["translation_engine"] = "nmt"
                        self._update_engine_button_style()
                        self._persist_settings()
                        self.var_status.set(self._tr("status_llm_not_ready"))
                        if open_setup:
                            self.open_llm_manager()
                        continue
                    chosen = self.var_ollama_model.get().strip()
                    names = {m["name"] for m in models}
                    if not chosen or chosen not in names:
                        chosen = self.ollama.pick_default_model(models)
                        self.var_ollama_model.set(chosen)
                        self.settings["ollama_model"] = chosen
                    self.var_engine.set("ollama")
                    self.settings["translation_engine"] = "ollama"
                    self._update_engine_button_style()
                    self._refresh_language_choices()
                    self._persist_settings()
                    if self.var_ollama_auto_warmup.get() and chosen:
                        self._warmup_ollama_async(chosen)
                    else:
                        self.var_status.set(self._tr("status_llm_ready", model=chosen))
                elif kind == "llm_warmup_done":
                    seq, model, ok, _ms, vram_gb, err = payload
                    if seq != self._warmup_seq:
                        continue
                    if ok:
                        self._loaded_ollama_model = model
                        if vram_gb > 0:
                            self.var_status.set(self._tr("status_llm_ready_vram", model=model, vram=f"{vram_gb:.1f}"))
                        else:
                            self.var_status.set(self._tr("status_llm_ready", model=model))
                    else:
                        self.var_status.set(self._tr("status_llm_not_ready"))
                elif kind == "llm_unloaded":
                    self.var_status.set(self._tr("status_llm_unloaded", model=payload))
                elif kind == "incoming_done":
                    seq, lang_code, conf, translated, elapsed_ms, target_home, engine_used, llm_model = payload
                    if seq != self._incoming_seq:
                        continue
                    if lang_code and lang_code != target_home:
                        self.detected_lang = lang_code
                        self.detected_conf = conf
                        self.settings["active_lang"] = lang_code
                        self._refresh_language_choices()
                        if self.txt_en_in.get("1.0", "end-1c").strip():
                            self._queue_reply_translation()
                        if engine_used == "ollama":
                            self.var_status.set(
                                self._tr(
                                    "status_llm_translated",
                                    model=llm_model,
                                    src=self._lang_name(lang_code),
                                    dst=self._lang_name(target_home),
                                    ms=elapsed_ms,
                                )
                            )
                        elif engine_used == "fallback":
                            self.var_status.set(
                                self._tr(
                                    "status_llm_fallback",
                                    src=self._lang_name(lang_code),
                                    dst=self._lang_name(target_home),
                                    ms=elapsed_ms,
                                )
                            )
                        else:
                            self.var_status.set(
                                self._tr(
                                    "status_translated_in",
                                    src=self._lang_name(lang_code),
                                    dst=self._lang_name(target_home),
                                    ms=elapsed_ms,
                                )
                            )
                    else:
                        self.var_status.set(self._tr("status_already_home", lang=self._lang_name(target_home)))
                    self._set_readonly_text(self.txt_en_out, translated)
                elif kind == "incoming_missing":
                    seq, lang_code, msg = payload
                    if seq != self._incoming_seq:
                        continue
                    if lang_code != self.home_lang:
                        self.detected_lang = lang_code
                        self._refresh_language_choices()
                    self._set_readonly_text(self.txt_en_out, msg)
                    self.var_status.set(self._tr("status_pack_needed", lang=self._lang_name(lang_code)))
                elif kind == "incoming_error":
                    seq, msg = payload
                    if seq != self._incoming_seq:
                        continue
                    self._set_readonly_text(self.txt_en_out, self._tr("error_translation_prefix", error=msg))
                    self.var_status.set(self._tr("status_trans_error"))
                elif kind == "reply_done":
                    seq, src_home, target, translated, elapsed_ms, engine_used, llm_model = payload
                    if seq != self._reply_seq:
                        continue
                    self._set_readonly_text(self.txt_reply_out, translated)
                    if self.var_auto_copy.get() and translated:
                        self._copy_widget_text(
                            self.txt_reply_out,
                            self._tr("status_reply_auto_copied", lang=self._lang_name(target), ms=elapsed_ms),
                        )
                    elif engine_used == "ollama":
                        self.var_status.set(
                            self._tr(
                                "status_llm_translated",
                                model=llm_model,
                                src=self._lang_name(src_home),
                                dst=self._lang_name(target),
                                ms=elapsed_ms,
                            )
                        )
                    elif engine_used == "fallback":
                        self.var_status.set(
                            self._tr(
                                "status_llm_fallback",
                                src=self._lang_name(src_home),
                                dst=self._lang_name(target),
                                ms=elapsed_ms,
                            )
                        )
                    else:
                        self.var_status.set(
                            self._tr(
                                "status_translated_reply",
                                src=self._lang_name(src_home),
                                dst=self._lang_name(target),
                                ms=elapsed_ms,
                            )
                        )
                elif kind == "reply_error":
                    seq, msg = payload
                    if seq != self._reply_seq:
                        continue
                    self._set_readonly_text(self.txt_reply_out, msg)
                    self.var_status.set(self._tr("status_reply_unavailable"))
        except queue.Empty:
            pass
        self.root.after(40, self._poll_queue)

    # ─── Dialogs: Credits, Settings, Offline Language Packs ──────────────────
    def open_credits(self) -> tk.Toplevel:
        t = self._current_theme()
        win = tk.Toplevel(self.root)
        win.title(self._tr("credits_title"))
        win.geometry("520x590")
        win.minsize(460, 560)
        win.resizable(True, True)
        win.configure(bg=t["panel"])
        win.transient(self.root)
        win.grab_set()

        wrap = tk.Frame(win, bg=t["panel"], padx=26, pady=18)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap,
            text=f"👑 {APP_NAME} v{APP_VERSION}",
            bg=t["panel"],
            fg=t["accent"],
            font=(FONT_FAMILY, 15, "bold"),
            justify="center",
        ).pack(pady=(0, 6))

        tk.Label(
            wrap,
            text=self._tr("credits_subtitle"),
            bg=t["panel"],
            fg=t["fg"],
            font=(FONT_FAMILY, 10, "bold"),
            justify="center",
        ).pack(pady=(0, 12))

        tk.Label(
            wrap,
            text=self._tr("credits_body"),
            bg=t["panel"],
            fg=t["fg_muted"],
            font=(FONT_FAMILY, 9),
            justify="center",
        ).pack(pady=(0, 16))

        links = [
            ("dwbeck.com", "https://www.dwbeck.com"),
            ("PasteKing & SpeakKing", "https://www.dwbeck.com/blog/pasteking.html"),
            (self._tr("credits_coffee"), "https://www.paypal.me/dwbeck"),
            (self._tr("credits_jules"), "https://www.dwbeck.com/memorial_website"),
        ]
        for label, url in links:
            lnk = tk.Label(
                wrap,
                text=label,
                bg=t["panel"],
                fg=t["accent"],
                font=(FONT_FAMILY, 9, "underline"),
                cursor="hand2",
                justify="center",
            )
            lnk.pack(pady=2)
            lnk.bind("<Button-1>", lambda _e, u=url: webbrowser.open(u))

        tk.Button(
            wrap,
            text=self._tr("credits_close"),
            command=win.destroy,
            bg=t["btn_bg"],
            fg=t["btn_fg"],
            activebackground=t["btn_hover"],
            bd=0,
            relief="flat",
            padx=20,
            pady=6,
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(pady=(14, 4))
        return win

    def open_settings(self) -> None:
        t = self._current_theme()
        win = tk.Toplevel(self.root)
        win.title(self._tr("settings_title"))
        win.geometry("450x300")
        win.resizable(False, False)
        win.configure(bg=t["panel"])
        win.transient(self.root)
        win.grab_set()

        wrap = tk.Frame(win, bg=t["panel"], padx=22, pady=18)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap,
            text=self._tr("settings_heading"),
            bg=t["panel"],
            fg=t["fg"],
            font=(FONT_FAMILY, 10, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        v_cap = tk.StringVar(value=self.settings.get("hotkey_capture", "<ctrl>+<alt>+t"))
        v_clip = tk.StringVar(value=self.settings.get("hotkey_clipboard", "<ctrl>+<alt>+c"))

        row1 = tk.Frame(wrap, bg=t["panel"])
        row1.pack(fill="x", pady=4)
        tk.Label(row1, text=self._tr("settings_capture_label"), bg=t["panel"], fg=t["fg_muted"], width=24, anchor="w").pack(side="left")
        tk.Entry(row1, textvariable=v_cap, bg=t["text_bg"], fg=t["fg"], insertbackground=t["accent"]).pack(side="left", fill="x", expand=True)

        row2 = tk.Frame(wrap, bg=t["panel"])
        row2.pack(fill="x", pady=4)
        tk.Label(row2, text=self._tr("settings_clip_label"), bg=t["panel"], fg=t["fg_muted"], width=24, anchor="w").pack(side="left")
        tk.Entry(row2, textvariable=v_clip, bg=t["text_bg"], fg=t["fg"], insertbackground=t["accent"]).pack(side="left", fill="x", expand=True)

        tk.Label(
            wrap,
            text=self._tr("settings_examples"),
            bg=t["panel"],
            fg=t["fg_muted"],
            font=(FONT_FAMILY, 8),
        ).pack(anchor="w", pady=(2, 12))

        tk.Checkbutton(
            wrap,
            text=self._tr("settings_hide_capture"),
            variable=self.var_hide_capture,
            bg=t["panel"],
            fg=t["fg"],
            selectcolor=t["bg"],
            activebackground=t["panel"],
            highlightthickness=0,
        ).pack(anchor="w", pady=2)

        def _save() -> None:
            self.settings["hotkey_capture"] = v_cap.get().strip()
            self.settings["hotkey_clipboard"] = v_clip.get().strip()
            self.settings["hide_during_capture"] = bool(self.var_hide_capture.get())
            self._persist_settings()
            self._build_menus_refresh()
            self._register_global_hotkeys()
            win.destroy()

        btns = tk.Frame(wrap, bg=t["panel"])
        btns.pack(fill="x", pady=(18, 0))
        tk.Button(
            btns, text=self._tr("settings_save"), command=_save, bg=t["accent"], fg=t["accent_fg"],
            bd=0, relief="flat", padx=16, pady=6, cursor="hand2", font=(FONT_FAMILY, 9, "bold"),
        ).pack(side="right", padx=(6, 0))
        tk.Button(
            btns, text=self._tr("settings_cancel"), command=win.destroy, bg=t["btn_bg"], fg=t["btn_fg"],
            bd=0, relief="flat", padx=14, pady=6, cursor="hand2", font=(FONT_FAMILY, 9),
        ).pack(side="right")

    def _build_menus_refresh(self) -> None:
        self._menu_file.delete(0, "end")
        self._menu_view.delete(0, "end")
        self._menu_langs.delete(0, "end")
        self._build_menus()

    def open_language_manager(self) -> None:
        t = self._current_theme()
        win = tk.Toplevel(self.root)
        win.title(self._tr("mgr_title"))
        win.geometry("480x500")
        win.configure(bg=t["panel"])
        win.transient(self.root)

        wrap = tk.Frame(win, bg=t["panel"], padx=16, pady=14)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap,
            text=self._tr("mgr_heading"),
            bg=t["panel"],
            fg=t["fg"],
            font=(FONT_FAMILY, 10, "bold"),
        ).pack(anchor="w")

        status_var = tk.StringVar(value=self._tr("mgr_loading"))
        tk.Label(
            wrap,
            textvariable=status_var,
            bg=t["panel"],
            fg=t["fg_muted"],
            font=(FONT_FAMILY, 8),
        ).pack(anchor="w", pady=(2, 8))

        pbar = ttk.Progressbar(wrap, mode="determinate", maximum=100)
        pbar.pack(fill="x", pady=(0, 8))

        list_frame = tk.Frame(wrap, bg=t["panel"])
        list_frame.pack(fill="both", expand=True)

        scroll = ttk.Scrollbar(list_frame, orient="vertical")
        listbox = tk.Listbox(
            list_frame,
            exportselection=False,
            bg=t["text_bg"],
            fg=t["fg"],
            selectbackground=t["accent"],
            selectforeground=t["accent_fg"],
            bd=1,
            relief="solid",
            highlightthickness=0,
            font=(FONT_FAMILY, 10),
            yscrollcommand=scroll.set,
        )
        scroll.configure(command=listbox.yview)
        scroll.pack(side="right", fill="y")
        listbox.pack(side="left", fill="both", expand=True)

        items_data: list[dict] = []

        def _refresh_list() -> None:
            installed = set(self.translator.get_installed_languages())
            listbox.delete(0, "end")
            for item in items_data:
                code = item["code"]
                mark = self._tr("mgr_installed_mark") if code in installed else self._tr("mgr_available_mark")
                listbox.insert("end", f"{self._lang_name(code)} ({code.upper()})  —  {mark}")

        def _populate_local_first() -> None:
            installed = self.translator.get_installed_languages()
            items_data.clear()
            for code in installed:
                items_data.append({"code": code, "name": self._lang_name(code)})
            _refresh_list()

        def _fetch_remote() -> None:
            try:
                remote = self.translator.list_remote_languages()
                if win.winfo_exists():
                    win.after(0, lambda: _apply_remote(remote))
            except Exception as exc:
                if win.winfo_exists():
                    win.after(0, lambda e=exc: status_var.set(self._tr("mgr_offline", error=e)))

        def _apply_remote(remote: list[dict]) -> None:
            items_data.clear()
            items_data.extend(remote)
            _refresh_list()
            status_var.set(self._tr("mgr_available_count", count=len(remote)))

        def _selected_code() -> str:
            sel = listbox.curselection()
            if not sel:
                return ""
            return items_data[sel[0]]["code"]

        def _download_selected() -> None:
            code = _selected_code()
            if not code:
                status_var.set(self._tr("mgr_select_first"))
                return
            btn_dl.configure(state="disabled")
            btn_rm.configure(state="disabled")
            pbar["value"] = 0

            def _worker() -> None:
                try:
                    self.translator.install_language_pair(
                        code,
                        progress_cb=lambda msg, frac: win.after(
                            0, lambda m=msg, f=frac: (status_var.set(m), pbar.configure(value=int(f * 100)))
                        ) if win.winfo_exists() else None,
                    )
                    if win.winfo_exists():
                        win.after(
                            0,
                            lambda: _finish(
                                self._tr("mgr_installed_done", lang=self._lang_name(code), code=code.upper()),
                                True,
                            ),
                        )
                except Exception as exc:
                    if win.winfo_exists():
                        win.after(0, lambda e=exc: _finish(self._tr("mgr_download_failed", error=e), False))

            def _finish(msg: str, ok: bool) -> None:
                status_var.set(msg)
                pbar["value"] = 100 if ok else 0
                btn_dl.configure(state="normal")
                btn_rm.configure(state="normal")
                _refresh_list()
                self._refresh_language_choices()

            threading.Thread(target=_worker, daemon=True).start()

        def _remove_selected() -> None:
            code = _selected_code()
            if not code:
                return
            if not mb.askyesno(
                self._tr("mgr_remove_title"),
                self._tr("mgr_remove_confirm", lang=self._lang_name(code), code=code.upper()),
                parent=win,
            ):
                return
            self.translator.remove_language_pair(code)
            if self.home_lang == code:
                self.set_home_language("en")
            _refresh_list()
            self._refresh_language_choices()
            status_var.set(self._tr("mgr_removed", lang=self._lang_name(code), code=code.upper()))

        btns = tk.Frame(wrap, bg=t["panel"])
        btns.pack(fill="x", pady=(10, 0))

        btn_dl = tk.Button(
            btns, text=self._tr("mgr_btn_download"), command=_download_selected, bg=t["accent"], fg=t["accent_fg"],
            bd=0, relief="flat", padx=12, pady=6, cursor="hand2", font=(FONT_FAMILY, 9, "bold"),
        )
        btn_dl.pack(side="left", padx=(0, 6))

        btn_rm = tk.Button(
            btns, text=self._tr("mgr_btn_remove"), command=_remove_selected, bg=t["btn_bg"], fg=t["btn_fg"],
            bd=0, relief="flat", padx=12, pady=6, cursor="hand2", font=(FONT_FAMILY, 9),
        )
        btn_rm.pack(side="left")

        tk.Button(
            btns, text=self._tr("mgr_btn_close"), command=win.destroy, bg=t["btn_bg"], fg=t["btn_fg"],
            bd=0, relief="flat", padx=14, pady=6, cursor="hand2", font=(FONT_FAMILY, 9),
        ).pack(side="right")

        _populate_local_first()
        threading.Thread(target=_fetch_remote, daemon=True).start()

    def open_llm_manager(self) -> tk.Toplevel:
        t = self._current_theme()
        win = tk.Toplevel(self.root)
        win.title(self._tr("llm_title"))
        win.geometry("680x810")
        win.minsize(600, 680)
        win.configure(bg=t["panel"])
        win.transient(self.root)

        wrap = tk.Frame(win, bg=t["panel"], padx=18, pady=12)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap,
            text=f"🧠 {self._tr('llm_heading')}",
            bg=t["panel"],
            fg=t["accent"],
            font=(FONT_FAMILY, 12, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        # ── Row 1: Ollama Service Status + Refresh + Start / Install ──
        status_card = tk.Frame(wrap, bg=t["bar"], padx=12, pady=8, bd=1, relief="solid", highlightbackground=t["border"])
        status_card.pack(fill="x", pady=(0, 8))

        var_svc = tk.StringVar(value="…")
        lbl_svc = tk.Label(
            status_card,
            textvariable=var_svc,
            bg=t["bar"],
            fg=t["fg"],
            font=(FONT_FAMILY, 9, "bold"),
        )
        lbl_svc.pack(side="left")

        btn_svc_action = tk.Button(
            status_card,
            text=self._tr("llm_btn_start"),
            bg=t["accent"],
            fg=t["accent_fg"],
            activebackground=t["accent_hover"],
            bd=0,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 8, "bold"),
        )
        # Packed only when Ollama is stopped or not installed

        website_url_holder = [OLLAMA_DOWNLOAD_PAGE_URL]

        btn_website = tk.Button(
            status_card,
            text=self._tr("llm_btn_website"),
            command=lambda: webbrowser.open(website_url_holder[0]),
            bg=t["btn_bg"],
            fg=t["accent"],
            activebackground=t["btn_hover"],
            bd=0,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 8, "bold"),
        )
        btn_website.pack(side="right", padx=(6, 0))

        btn_refresh = tk.Button(
            status_card,
            text=self._tr("llm_btn_refresh"),
            bg=t["btn_bg"],
            fg=t["btn_fg"],
            activebackground=t["btn_hover"],
            bd=0,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 8),
        )
        btn_refresh.pack(side="right")

        # ── Row 2: Translation Engine Mode (stacked vertically so translated labels never clip) ──
        mode_card = tk.Frame(wrap, bg=t["panel"], pady=2)
        mode_card.pack(fill="x", pady=(0, 6))
        tk.Label(
            mode_card,
            text=self._tr("llm_section_mode"),
            bg=t["panel"],
            fg=t["fg_muted"],
            font=(FONT_FAMILY, 8, "bold"),
        ).pack(anchor="w")
        tk.Radiobutton(
            mode_card,
            text=self._tr("engine_nmt_label"),
            variable=self.var_engine,
            value="nmt",
            command=lambda: self.set_translation_engine("nmt"),
            bg=t["panel"],
            fg=t["fg"],
            selectcolor=t["bg"],
            activebackground=t["panel"],
            highlightthickness=0,
            font=(FONT_FAMILY, 9),
        ).pack(anchor="w", pady=(2, 0))
        tk.Radiobutton(
            mode_card,
            text=self._tr("engine_llm_label"),
            variable=self.var_engine,
            value="ollama",
            command=lambda: self.set_translation_engine("ollama"),
            bg=t["panel"],
            fg=t["fg"],
            selectcolor=t["bg"],
            activebackground=t["panel"],
            highlightthickness=0,
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(anchor="w")

        # ── Row 3: Active Model & Warm-Up ──
        active_card = tk.Frame(wrap, bg=t["bar"], padx=12, pady=9, bd=1, relief="solid", highlightbackground=t["border"])
        active_card.pack(fill="x", pady=(0, 8))

        tk.Label(
            active_card,
            text=self._tr("llm_section_active"),
            bg=t["bar"],
            fg=t["fg"],
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(anchor="w", pady=(0, 5))

        pick_row = tk.Frame(active_card, bg=t["bar"])
        pick_row.pack(fill="x", pady=(0, 5))
        tk.Label(pick_row, text=self._tr("llm_active_model"), bg=t["bar"], fg=t["fg_muted"], font=(FONT_FAMILY, 9)).pack(side="left", padx=(0, 6))

        combo_model = ttk.Combobox(
            pick_row,
            textvariable=self.var_ollama_model,
            state="readonly",
            font=(FONT_FAMILY, 9, "bold"),
        )
        combo_model.pack(side="left", fill="x", expand=True)

        action_row = tk.Frame(active_card, bg=t["bar"])
        action_row.pack(fill="x", pady=(0, 4))

        btn_warm = tk.Button(
            action_row,
            text=self._tr("llm_btn_warmup"),
            bg=t["accent"],
            fg=t["accent_fg"],
            activebackground=t["accent_hover"],
            bd=0,
            relief="flat",
            padx=12,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 8, "bold"),
        )
        btn_warm.pack(side="left", padx=(0, 6))

        btn_unload = tk.Button(
            action_row,
            text=self._tr("llm_btn_unload"),
            bg=t["btn_bg"],
            fg=t["btn_fg"],
            activebackground=t["btn_hover"],
            bd=0,
            relief="flat",
            padx=12,
            pady=4,
            cursor="hand2",
            font=(FONT_FAMILY, 8),
        )
        btn_unload.pack(side="left", padx=(0, 10))

        var_vram = tk.StringVar(value=self._tr("llm_vram_idle"))
        tk.Label(action_row, textvariable=var_vram, bg=t["bar"], fg=t["fg_muted"], font=(FONT_FAMILY, 8)).pack(side="left")

        combo_model.bind("<<ComboboxSelected>>", lambda _e: self.set_ollama_model(self.var_ollama_model.get(), warm_now=False))

        tk.Checkbutton(
            active_card,
            text=self._tr("llm_chk_warmup"),
            variable=self.var_ollama_auto_warmup,
            command=self._persist_settings,
            bg=t["bar"],
            fg=t["fg"],
            selectcolor=t["panel"],
            activebackground=t["bar"],
            highlightthickness=0,
            font=(FONT_FAMILY, 8),
        ).pack(anchor="w")
        tk.Checkbutton(
            active_card,
            text=self._tr("llm_chk_unload"),
            variable=self.var_ollama_unload_exit,
            command=self._persist_settings,
            bg=t["bar"],
            fg=t["fg"],
            selectcolor=t["panel"],
            activebackground=t["bar"],
            highlightthickness=0,
            font=(FONT_FAMILY, 8),
        ).pack(anchor="w")
        tk.Checkbutton(
            active_card,
            text=self._tr("llm_chk_context"),
            variable=self.var_ollama_reply_context,
            command=self._persist_settings,
            bg=t["bar"],
            fg=t["fg"],
            selectcolor=t["panel"],
            activebackground=t["bar"],
            highlightthickness=0,
            font=(FONT_FAMILY, 8),
        ).pack(anchor="w")

        # ── Row 4: Local Storage Folder ──
        storage_dir = self.ollama.get_models_dir(str(self.settings.get("ollama_models_dir") or ""))
        stor_row = tk.Frame(wrap, bg=t["panel"])
        stor_row.pack(fill="x", pady=(0, 2))
        tk.Label(stor_row, text=self._tr("llm_storage_label"), bg=t["panel"], fg=t["fg_muted"], font=(FONT_FAMILY, 8, "bold")).pack(side="left", padx=(0, 4))
        tk.Label(stor_row, text=storage_dir, bg=t["panel"], fg=t["fg"], font=(FONT_FAMILY, 8), anchor="w").pack(side="left", fill="x", expand=True)

        def _open_storage() -> None:
            try:
                os.makedirs(storage_dir, exist_ok=True)
                if sys.platform == "win32":
                    os.startfile(storage_dir)  # type: ignore[attr-defined]
                else:
                    webbrowser.open(f"file://{storage_dir}")
            except Exception:
                pass

        tk.Button(
            stor_row,
            text=self._tr("llm_btn_open_folder"),
            command=_open_storage,
            bg=t["btn_bg"],
            fg=t["btn_fg"],
            activebackground=t["btn_hover"],
            bd=0,
            relief="flat",
            padx=8,
            pady=2,
            cursor="hand2",
            font=(FONT_FAMILY, 8),
        ).pack(side="right")

        tk.Label(
            wrap,
            text=self._tr("llm_storage_note"),
            bg=t["panel"],
            fg=t["fg_muted"],
            font=(FONT_FAMILY, 8),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        # ── Footer (packed side="bottom" first so buttons NEVER get clipped off-screen!) ──
        btns = tk.Frame(wrap, bg=t["panel"])
        btns.pack(fill="x", side="bottom", pady=(6, 0))

        pbar = ttk.Progressbar(wrap, mode="determinate", maximum=100)
        pbar.pack(fill="x", side="bottom", pady=(2, 4))

        var_mgr_status = tk.StringVar(value=self._tr("llm_ready_hint"))
        tk.Label(wrap, textvariable=var_mgr_status, bg=t["panel"], fg=t["fg_muted"], font=(FONT_FAMILY, 8), anchor="w").pack(fill="x", side="bottom")

        custom_row = tk.Frame(wrap, bg=t["panel"])
        custom_row.pack(fill="x", side="bottom", pady=(4, 6))
        tk.Label(custom_row, text=self._tr("llm_custom_model"), bg=t["panel"], fg=t["fg_muted"], font=(FONT_FAMILY, 8)).pack(side="left", padx=(0, 6))
        var_custom = tk.StringVar(value="")
        ent_custom = tk.Entry(custom_row, textvariable=var_custom, bg=t["text_bg"], fg=t["fg"], insertbackground=t["accent"], font=(FONT_FAMILY, 9))
        ent_custom.pack(side="left", fill="x", expand=True)

        # ── Row 5: Model List (Installed + Recommended) ──
        tk.Label(
            wrap,
            text=self._tr("llm_section_models"),
            bg=t["panel"],
            fg=t["fg"],
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(anchor="w", pady=(0, 4))

        list_frame = tk.Frame(wrap, bg=t["panel"])
        list_frame.pack(fill="both", expand=True, pady=(0, 4))

        scroll = ttk.Scrollbar(list_frame, orient="vertical")
        hscroll = ttk.Scrollbar(list_frame, orient="horizontal")
        listbox = tk.Listbox(
            list_frame,
            height=7,
            exportselection=False,
            bg=t["text_bg"],
            fg=t["fg"],
            selectbackground=t["accent"],
            selectforeground=t["accent_fg"],
            bd=1,
            relief="solid",
            highlightthickness=0,
            font=(FONT_FAMILY, 8),
            yscrollcommand=scroll.set,
            xscrollcommand=hscroll.set,
        )
        scroll.configure(command=listbox.yview)
        hscroll.configure(command=listbox.xview)
        scroll.pack(side="right", fill="y")
        hscroll.pack(side="bottom", fill="x")
        listbox.pack(side="left", fill="both", expand=True)

        catalog_items: list[dict] = []
        cancel_evt = threading.Event()

        def _render_catalog(installed_models: list[dict]) -> None:
            catalog_items.clear()
            installed_map = {m["name"].lower(): m for m in installed_models}
            seen: set[str] = set()

            for rec in RECOMMENDED_LLM_MODELS:
                rname = rec["name"]
                seen.add(rname.lower())
                inst = installed_map.get(rname.lower())
                size_str = f"{inst['size_gb']:.1f} GB" if inst else rec["size_hint"]
                mark = f"✓ {self._tr('llm_mark_installed')}" if inst else self._tr("llm_mark_available")
                catalog_items.append(
                    {
                        "name": inst["name"] if inst else rname,
                        "installed": inst is not None,
                        "label": f"{rname}  ({size_str}) — {mark}  •  {rec['desc']}",
                    }
                )

            for m in installed_models:
                if m["name"].lower() in seen:
                    continue
                tag = f" [{self._tr('llm_tag_experimental')}]" if m.get("experimental") else ""
                catalog_items.append(
                    {
                        "name": m["name"],
                        "installed": True,
                        "label": f"{m['name']}  ({m['size_gb']:.1f} GB) — ✓ {self._tr('llm_mark_installed')}{tag}",
                    }
                )

            prev_sel = listbox.curselection()
            listbox.delete(0, "end")
            for item in catalog_items:
                listbox.insert("end", item["label"])
            if catalog_items:
                if prev_sel and prev_sel[0] < len(catalog_items):
                    listbox.selection_set(prev_sel[0])
                else:
                    default_idx = next(
                        (i for i, it in enumerate(catalog_items) if not it["installed"]),
                        0,
                    )
                    listbox.selection_set(default_idx)

            names = [m["name"] for m in installed_models]
            combo_model.configure(values=names)
            cur = self.var_ollama_model.get().strip()
            if names and (not cur or cur not in names):
                chosen = self.ollama.pick_default_model(installed_models)
                self.var_ollama_model.set(chosen)
                self.settings["ollama_model"] = chosen

        def _apply_state(status: dict, models: list[dict], running: list[dict]) -> None:
            if not win.winfo_exists():
                return
            state = status["state"]
            if state == "connected":
                var_svc.set(f"● {self._tr('llm_status_connected', ver=status.get('version') or '?')}")
                lbl_svc.configure(fg=t["accent"])
                website_url_holder[0] = OLLAMA_LIBRARY_URL
                btn_svc_action.pack_forget()
                btn_warm.configure(state="normal" if models else "disabled")
                btn_dl.configure(state="normal")
            elif state == "stopped":
                var_svc.set(f"● {self._tr('llm_status_stopped')}")
                lbl_svc.configure(fg=t["fg_muted"])
                website_url_holder[0] = OLLAMA_DOWNLOAD_PAGE_URL
                btn_svc_action.configure(state="normal", text=self._tr("llm_btn_start"), bg=t["accent"], fg=t["accent_fg"], command=_do_start_ollama)
                btn_svc_action.pack(side="right", padx=(6, 0))
                btn_warm.configure(state="disabled")
                btn_dl.configure(state="disabled")
            else:
                var_svc.set(f"● {self._tr('llm_status_not_installed')}")
                lbl_svc.configure(fg=t["fg_muted"])
                website_url_holder[0] = OLLAMA_DOWNLOAD_PAGE_URL
                btn_svc_action.configure(state="normal", text=self._tr("llm_btn_install"), bg=t["accent"], fg=t["accent_fg"], command=_do_install_ollama)
                btn_svc_action.pack(side="right", padx=(6, 0))
                btn_warm.configure(state="disabled")
                btn_dl.configure(state="disabled")

            if running:
                info = ", ".join(f"{r['name']} ({r['size_vram_gb']:.1f} GB)" for r in running)
                var_vram.set(self._tr("llm_vram_loaded", info=info))
                btn_unload.configure(state="normal")
            else:
                var_vram.set(self._tr("llm_vram_idle"))
                btn_unload.configure(state="disabled")

            _render_catalog(models)

        def _refresh_async() -> None:
            def _worker() -> None:
                status = self.ollama.get_status(timeout=1.5)
                models: list[dict] = []
                running: list[dict] = []
                if status["state"] == "connected":
                    try:
                        models = self.ollama.list_models(include_experimental=True)
                    except Exception:
                        models = []
                    running = self.ollama.get_running_models()
                    self._ollama_models_cache = models
                if win.winfo_exists():
                    win.after(0, lambda: _apply_state(status, models, running))

            threading.Thread(target=_worker, daemon=True).start()

        def _do_start_ollama() -> None:
            btn_svc_action.configure(state="disabled")
            var_mgr_status.set("Starting Ollama…")

            def _worker() -> None:
                ok, msg = self.ollama.start_service(str(self.settings.get("ollama_models_dir") or ""))
                if win.winfo_exists():
                    win.after(0, lambda: (var_mgr_status.set(msg), _refresh_async()))

            threading.Thread(target=_worker, daemon=True).start()

        def _do_install_ollama() -> None:
            cancel_evt.clear()
            btn_svc_action.configure(state="disabled")
            btn_cancel.configure(state="normal")
            pbar["value"] = 0

            def _worker() -> None:
                ok, msg = self.ollama.download_and_launch_installer(
                    dest_dir=DATA_DIR,
                    progress_cb=lambda s, f: win.after(
                        0, lambda s=s, f=f: (var_mgr_status.set(s), pbar.configure(value=int(f * 100)))
                    ) if win.winfo_exists() else None,
                    cancel_event=cancel_evt,
                )
                if win.winfo_exists():
                    win.after(
                        0,
                        lambda: (
                            var_mgr_status.set(msg),
                            btn_cancel.configure(state="disabled"),
                            btn_svc_action.configure(state="normal"),
                            _refresh_async(),
                        ),
                    )

            threading.Thread(target=_worker, daemon=True).start()

        def _selected_model_name() -> str:
            custom = var_custom.get().strip()
            if custom:
                return custom
            sel = listbox.curselection()
            if not sel:
                return ""
            return catalog_items[sel[0]]["name"]

        def _do_warm_up() -> None:
            model = self.var_ollama_model.get().strip()
            if not model:
                return
            btn_warm.configure(state="disabled")
            var_mgr_status.set(self._tr("status_llm_warming", model=model))

            def _worker() -> None:
                keep_alive = str(self.settings.get("ollama_keep_alive") or "10m")
                ok, ms, err = self.ollama.warm_up(model, keep_alive=keep_alive)
                if ok:
                    self._loaded_ollama_model = model
                if win.winfo_exists():
                    win.after(
                        0,
                        lambda: (
                            var_mgr_status.set(
                                f"{self._tr('status_llm_ready', model=model)} ({ms} ms)" if ok else f"Warm-up failed: {err}"
                            ),
                            btn_warm.configure(state="normal"),
                            _refresh_async(),
                        ),
                    )

            threading.Thread(target=_worker, daemon=True).start()

        def _do_unload() -> None:
            model = self._loaded_ollama_model or self.var_ollama_model.get().strip()
            running = self.ollama.get_running_models()
            targets = list({r["name"] for r in running} | ({model} if model else set()))

            def _worker() -> None:
                for name in targets:
                    self.ollama.unload_model(name, timeout=3.0)
                self._loaded_ollama_model = ""
                if win.winfo_exists():
                    win.after(0, lambda: (var_mgr_status.set(self._tr("llm_vram_idle")), _refresh_async()))

            threading.Thread(target=_worker, daemon=True).start()

        def _do_download() -> None:
            name = _selected_model_name()
            if not name:
                var_mgr_status.set(self._tr("llm_download_select_first"))
                return
            cancel_evt.clear()
            btn_dl.configure(state="disabled")
            btn_rm.configure(state="disabled")
            btn_cancel.configure(state="normal")
            var_mgr_status.set(self._tr("llm_download_starting", model=name))
            pbar.configure(mode="indeterminate")
            pbar.start(12)
            det_started = [False]

            def _on_prog(s: str, f: float) -> None:
                if not win.winfo_exists():
                    return
                if not det_started[0] and f > 0:
                    det_started[0] = True
                    pbar.stop()
                    pbar.configure(mode="determinate", value=int(f * 100))
                elif det_started[0]:
                    pbar.configure(value=int(f * 100))
                var_mgr_status.set(s)

            def _worker() -> None:
                ok, msg = self.ollama.pull_model(
                    name,
                    progress_cb=lambda s, f: win.after(0, lambda s=s, f=f: _on_prog(s, f)) if win.winfo_exists() else None,
                    cancel_event=cancel_evt,
                )
                if win.winfo_exists():
                    def _finish() -> None:
                        pbar.stop()
                        pbar.configure(mode="determinate", value=100 if ok else 0)
                        var_mgr_status.set(msg)
                        if ok and var_custom.get().strip() == name:
                            var_custom.set("")
                        btn_dl.configure(state="normal")
                        btn_rm.configure(state="normal")
                        btn_cancel.configure(state="disabled")
                        _refresh_async()

                    win.after(0, _finish)

            threading.Thread(target=_worker, daemon=True).start()

        def _do_cancel() -> None:
            cancel_evt.set()
            btn_cancel.configure(state="disabled")

        def _do_remove() -> None:
            sel = listbox.curselection()
            if not sel:
                return
            item = catalog_items[sel[0]]
            if not item.get("installed"):
                return
            name = item["name"]
            if not mb.askyesno(
                self._tr("llm_remove_title"),
                self._tr("llm_remove_confirm", model=name),
                parent=win,
            ):
                return
            ok, msg = self.ollama.delete_model(name)
            var_mgr_status.set(msg)
            if ok and self.var_ollama_model.get().strip() == name:
                self.var_ollama_model.set("")
                self.settings["ollama_model"] = ""
                self._persist_settings()
            _refresh_async()

        btn_refresh.configure(command=_refresh_async)
        btn_warm.configure(command=_do_warm_up)
        btn_unload.configure(command=_do_unload)

        btn_dl = tk.Button(
            btns, text=self._tr("llm_btn_download"), command=_do_download,
            bg=t["accent"], fg=t["accent_fg"], bd=0, relief="flat", padx=12, pady=6, cursor="hand2", font=(FONT_FAMILY, 9, "bold"),
        )
        btn_dl.pack(side="left", padx=(0, 6))

        btn_cancel = tk.Button(
            btns, text=self._tr("llm_btn_cancel"), command=_do_cancel, state="disabled",
            bg=t["btn_bg"], fg=t["btn_fg"], bd=0, relief="flat", padx=10, pady=6, cursor="hand2", font=(FONT_FAMILY, 9),
        )
        btn_cancel.pack(side="left", padx=(0, 6))

        btn_rm = tk.Button(
            btns, text=self._tr("llm_btn_remove"), command=_do_remove,
            bg=t["btn_bg"], fg=t["btn_fg"], bd=0, relief="flat", padx=10, pady=6, cursor="hand2", font=(FONT_FAMILY, 9),
        )
        btn_rm.pack(side="left")

        tk.Button(
            btns, text=self._tr("llm_btn_close"), command=win.destroy,
            bg=t["btn_bg"], fg=t["btn_fg"], bd=0, relief="flat", padx=14, pady=6, cursor="hand2", font=(FONT_FAMILY, 9),
        ).pack(side="right")

        _refresh_async()
        return win

    # ─── Persistence & Shutdown ──────────────────────────────────────────────
    def _persist_settings(self) -> None:
        if self.demo_mode:
            return
        try:
            self.settings["geometry"] = self.root.geometry()
        except Exception:
            pass
        self.settings["auto_copy_reply"] = bool(self.var_auto_copy.get())
        self.settings["auto_watch_clipboard"] = bool(self.var_watch_clip.get())
        self.settings["hide_during_capture"] = bool(self.var_hide_capture.get())
        self.settings["pinned"] = bool(self.var_pin.get())
        self.settings["theme"] = self.var_theme.get()
        self.settings["home_lang"] = self.home_lang
        self.settings["active_lang"] = self.detected_lang
        self.settings["translation_engine"] = self.var_engine.get()
        self.settings["ollama_model"] = self.var_ollama_model.get().strip()
        self.settings["ollama_auto_warmup"] = bool(self.var_ollama_auto_warmup.get())
        self.settings["ollama_unload_on_exit"] = bool(self.var_ollama_unload_exit.get())
        self.settings["ollama_use_reply_context"] = bool(self.var_ollama_reply_context.get())
        save_settings(self.settings)

    def _on_close(self) -> None:
        if self._clip_timer is not None:
            try:
                self.root.after_cancel(self._clip_timer)
            except Exception:
                pass
        self.hotkeys.stop()
        if self.var_ollama_unload_exit.get() and self._loaded_ollama_model:
            try:
                self.ollama.unload_model(self._loaded_ollama_model, timeout=1.5)
            except Exception:
                pass
        self._persist_settings()
        self.root.destroy()

    # ─── Demo Screenshot Helper (for automated visual QA) ────────────────────
    def load_demo_and_capture(
        self,
        out_path: str,
        theme: str | None = None,
        home_lang: str | None = None,
        engine: str | None = None,
        open_llm_manager: bool = False,
        open_credits: bool = False,
        lang_filter: str | None = None,
    ) -> None:
        if theme and theme in THEMES:
            self.var_theme.set(theme)
            self._apply_theme()

        if home_lang:
            hl = home_lang.lower()
            if hl in self.translator.get_supported_languages():
                self.home_lang = hl
                self.var_home_lang.set(hl)
                self._ui_strings = load_ui_strings(hl, DATA_DIR)
                self._apply_ui_language()

        if engine in ("nmt", "ollama"):
            self.var_engine.set(engine)
            self._update_engine_button_style()

        if open_credits:
            self.root.geometry("620x760+120+80")
            self.root.wm_attributes("-topmost", False)
            self.root.deiconify()
            self.root.update()
            cred_win = self.open_credits()
            cred_win.geometry("520x590+180+90")
            cred_win.update()
            self.root.after(450, lambda: self._grab_window_to(out_path, target_widget=cred_win))
            return

        if open_llm_manager:
            self.root.geometry("620x760+120+80")
            self.root.wm_attributes("-topmost", False)
            self.root.deiconify()
            self.root.update()
            mgr_win = self.open_llm_manager()
            mgr_win.geometry("680x810+160+50")
            mgr_win.update()
            self.root.after(1200, lambda: self._grab_window_to(out_path, target_widget=mgr_win))
            return

        if self.home_lang == "fr":
            src_lang = "de"
            sample_in = "Guten Tag! Wo ist die nächste Taverne? Vielen Dank."
            sample_reply_home = "Juste après le vieux pont sur votre gauche !"
        else:
            src_lang = "fr"
            sample_in = "Mdrr bien joué mec, t'as géré ce boss !"
            sample_reply_home = "Just past the old bridge on your left!"

        if self.var_engine.get() == "ollama":
            model = self.var_ollama_model.get().strip()
            if not model:
                try:
                    model = self.ollama.pick_default_model(self.ollama.list_models(include_experimental=True))
                except Exception:
                    model = ""
            if model:
                self.var_ollama_model.set(model)
                try:
                    home_out, ms1 = self.ollama.translate(sample_in, src_lang, self.home_lang, model=model)
                    reply_out, ms2 = self.ollama.translate(sample_reply_home, self.home_lang, src_lang, model=model)
                    self.ollama.unload_model(model, timeout=2.0)
                    status_msg = self._tr(
                        "status_llm_translated",
                        model=model,
                        src=self._lang_name(src_lang),
                        dst=self._lang_name(self.home_lang),
                        ms=ms1,
                    )
                except Exception:
                    home_out, ms1 = self.translator.translate(sample_in, src_lang, self.home_lang)
                    reply_out, ms2 = self.translator.translate(sample_reply_home, self.home_lang, src_lang)
                    status_msg = self._tr(
                        "status_llm_fallback",
                        src=self._lang_name(src_lang),
                        dst=self._lang_name(self.home_lang),
                        ms=ms1,
                    )
            else:
                home_out, ms1 = self.translator.translate(sample_in, src_lang, self.home_lang)
                reply_out, ms2 = self.translator.translate(sample_reply_home, self.home_lang, src_lang)
                status_msg = self._tr("status_llm_not_ready")
        else:
            home_out, ms1 = self.translator.translate(sample_in, src_lang, self.home_lang)
            reply_out, ms2 = self.translator.translate(sample_reply_home, self.home_lang, src_lang)
            status_msg = self._tr(
                "status_demo_pair",
                src=self._lang_name(src_lang),
                dst=self._lang_name(self.home_lang),
                ms1=ms1,
                ms2=ms2,
            )

        self.detected_lang = src_lang
        self._refresh_language_choices()
        self._set_incoming_text(sample_in, trigger_translate=False)
        self._set_readonly_text(self.txt_en_out, home_out)
        self.txt_en_in.insert("1.0", sample_reply_home)
        self.txt_en_in.edit_modified(False)
        self._set_readonly_text(self.txt_reply_out, reply_out)
        self.var_status.set(status_msg)
        if lang_filter:
            self._lang_filter_is_placeholder = False
            self.var_lang_filter.set(lang_filter)
            self.ent_lang_filter.configure(fg=self._current_theme()["fg"])
            self._apply_lang_filter(update_status=True)

        self.root.geometry("620x760+120+80")
        self.root.wm_attributes("-topmost", False)
        self.root.deiconify()
        self.root.update()
        self.root.after(450, lambda: self._grab_window_to(out_path))

    def _grab_window_to(self, out_path: str, target_widget: tk.Misc | None = None) -> None:
        win = target_widget if target_widget is not None else self.root
        win.update_idletasks()
        win.update()
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        img = None

        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                user32 = ctypes.windll.user32
                gdi32 = ctypes.windll.gdi32
                hwnd = int(win.winfo_id())
                # Get top-level frame HWND for title bar + client area
                top_hwnd = user32.GetAncestor(hwnd, 2) or hwnd

                rect = wintypes.RECT()
                user32.GetWindowRect(top_hwnd, ctypes.byref(rect))
                w = max(1, rect.right - rect.left)
                h = max(1, rect.bottom - rect.top)

                hwnd_dc = user32.GetWindowDC(top_hwnd)
                mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
                bitmap = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
                old_obj = gdi32.SelectObject(mem_dc, bitmap)

                # PW_RENDERFULLCONTENT = 2 captures offscreen/occluded windows cleanly
                ok = user32.PrintWindow(top_hwnd, mem_dc, 2)
                if not ok:
                    ok = user32.PrintWindow(top_hwnd, mem_dc, 0)

                class BITMAPINFOHEADER(ctypes.Structure):
                    _fields_ = [
                        ("biSize", wintypes.DWORD),
                        ("biWidth", wintypes.LONG),
                        ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD),
                        ("biBitCount", wintypes.WORD),
                        ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD),
                        ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG),
                        ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD),
                    ]

                bmi = BITMAPINFOHEADER()
                bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bmi.biWidth = w
                bmi.biHeight = -h  # top-down
                bmi.biPlanes = 1
                bmi.biBitCount = 32
                bmi.biCompression = 0

                buf = ctypes.create_string_buffer(w * h * 4)
                gdi32.GetDIBits(mem_dc, bitmap, 0, h, buf, ctypes.byref(bmi), 0)

                gdi32.SelectObject(mem_dc, old_obj)
                gdi32.DeleteObject(bitmap)
                gdi32.DeleteDC(mem_dc)
                user32.ReleaseDC(top_hwnd, hwnd_dc)

                if ok:
                    img = Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1)
            except Exception:
                img = None

        if img is None:
            from PIL import ImageGrab

            x = self.root.winfo_rootx()
            y = self.root.winfo_rooty()
            w = self.root.winfo_width()
            h = self.root.winfo_height()
            img = ImageGrab.grab(bbox=(x - 8, y - 34, x + w + 8, y + h + 8), all_screens=True)

        img.save(out_path)
        print(f"SCREENSHOT_SAVED={out_path} SIZE={img.size}")
        self.root.destroy()


def _run_self_test() -> int:
    """Headless smoke check for frozen Windows/macOS/Linux release bundles."""
    from lingua import Language

    import i18n
    import ocr_engine
    import ollama_engine
    import translator_engine

    all_ai = translator_engine.get_all_ai_languages()
    assert len(all_ai) >= 100, f"Expected 100+ AI languages, got {len(all_ai)}"
    lingua_langs = list(Language.all())
    assert len(lingua_langs) == 75, f"Expected 75 Lingua languages, got {len(lingua_langs)}"

    en_keys = set(i18n.UI_STRINGS["en"].keys())
    for lang in i18n.BUILTIN_UI_LANGUAGES:
        missing = en_keys - set(i18n.UI_STRINGS[lang].keys())
        assert not missing, f"i18n {lang} missing: {sorted(missing)}"

    assert callable(ocr_engine.OfflineOCR)
    assert callable(ollama_engine.OllamaTranslator)
    print(f"TRANSLATEKING_SELF_TEST_OK version={APP_VERSION} ai_langs={len(all_ai)} lingua={len(lingua_langs)}")
    return 0


def main() -> None:
    if "--self-test" in sys.argv:
        sys.exit(_run_self_test())

    demo_out = None
    demo_theme = None
    demo_home = None
    demo_engine = None
    demo_filter = None
    open_llm = "--open-llm-manager" in sys.argv
    open_credits = "--open-credits" in sys.argv
    if "--demo-screenshot" in sys.argv:
        idx = sys.argv.index("--demo-screenshot")
        if idx + 1 < len(sys.argv):
            demo_out = sys.argv[idx + 1]
    if "--theme" in sys.argv:
        idx = sys.argv.index("--theme")
        if idx + 1 < len(sys.argv):
            demo_theme = sys.argv[idx + 1]
    if "--home-lang" in sys.argv:
        idx = sys.argv.index("--home-lang")
        if idx + 1 < len(sys.argv):
            demo_home = sys.argv[idx + 1]
    if "--engine" in sys.argv:
        idx = sys.argv.index("--engine")
        if idx + 1 < len(sys.argv):
            demo_engine = sys.argv[idx + 1]
    if "--filter" in sys.argv:
        idx = sys.argv.index("--filter")
        if idx + 1 < len(sys.argv):
            demo_filter = sys.argv[idx + 1]

    root = tk.Tk()
    app = TranslateKingApp(root, demo_mode=bool(demo_out))
    if demo_out:
        app.load_demo_and_capture(
            demo_out,
            theme=demo_theme,
            home_lang=demo_home,
            engine=demo_engine,
            open_llm_manager=open_llm,
            open_credits=open_credits,
            lang_filter=demo_filter,
        )
    root.mainloop()


if __name__ == "__main__":
    main()
