# TranslateKing

**A free, calm, 100% offline screen OCR and two-way translator for Windows.**

Drag a box over text anywhere on your screen (including games, browsers, PDFs, and images). As soon as you let go of the mouse, TranslateKing reads the text offline, detects the language automatically, pastes it into the top box, and shows the translation in your chosen **Home Language** (English by default) right below it. Type your reply in your Home Language and TranslateKing translates it straight back into the detected language, ready to copy and paste.

No accounts, no cloud uploads, no monthly fees, and no tracking.

---

## Quick Start

Double-click **`Launch_TranslateKing.bat`** (or run `src\translateking.pyw`).

### Default Global Shortcuts
- **`Ctrl+Alt+T`** (or the **Copy from screen** button): Freeze the screen, drag a box around any text, and release to capture and translate immediately. Press `Esc` or right-click to cancel.
- **`Ctrl+Alt+C`**: Translate whatever text is currently on your clipboard.
- Both shortcuts can be customised anytime in **File → Settings & Hotkeys…**.

---

## Included Offline Features

- **Home Language & Live UI Switching:** English is the default, or switch under **Languages → Home Language (My Language)** to French, Spanish, German, Italian, Portuguese, Chinese, or any installed language pack. The entire interface switches immediately with no restart, incoming text translates into your Home Language, and your typed reply translates straight back into whatever language was detected on screen.
- **Any-to-Any Offline Pivot Translation:** When your Home Language is not English (for example, German to French or Chinese to French), TranslateKing automatically chains two offline models via English so every installed pack works together with zero extra downloads.
- **Optional Local AI Mode (Ollama):** Click the **Offline / AI** toggle in the top bar (or open **Languages → Local AI (Ollama) Setup & Models…**) to use a local large language model for context-aware translation of idioms, slang, gaming chat, and slightly garbled OCR text.
  - **Built-in setup & model manager:** Detects whether Ollama is connected, stopped, or not installed; starts Ollama or downloads the official installer; includes a direct **`ollama.com`** link to grab Ollama or browse models; and lets you download, warm up, remove, and manage models in your shared local Ollama folder (zero duplicate GBs).
  - **Optional reply context:** In AI Mode, TranslateKing can optionally share the top box as read-only context when translating your reply so tone and formality (`tu` vs `vous`) match naturally. Note: context captured from OCR may not always be accurate, and you can toggle it off anytime in **View** or the Local AI setup window.
  - **100+ native languages & quick filter:** In AI Mode, the bottom language dropdown unlocks **100+ languages** (including English whenever your Home Language is set to something else) while Offline Packs mode stays focused on your installed packs. Type into the compact **Filter…** box right beside the dropdown (for example, `Sw` for Swedish/Swahili or `Fr` for French) and press **Enter** to jump straight to it. Automatic language detection covers all 75 languages built into Lingua.
  - **Warm-up & VRAM hygiene:** Pre-warms your chosen model automatically when AI Mode is active for faster responses, and unloads it (`keep_alive: 0`) when you switch back to Offline Packs or close TranslateKing so VRAM returns straight back to your games.
  - **Graceful fallback:** All calls stay strictly on localhost (`127.0.0.1`), and if Ollama is unavailable TranslateKing falls back smoothly to your installed Offline Packs.
- **Game-friendly multilingual OCR (`RapidOCR` + `PP-OCRv6`):** Automatically upscales tiny subtitles and chat text, pads edges cleanly, and handles dark game HUD backgrounds with bright text. Uses the all-in-one **PP-OCRv6 Multilingual** model by default, reading Chinese, Japanese, Korean, Cyrillic, and accented Latin (French, Spanish, German, Italian, Portuguese) with no script switching needed. Manual script overrides remain available under **Languages → OCR Script**.
- **Automatic Language Detection (`Lingua`):** Reliable even on short 2 to 5 word chat phrases.
- **6 Pre-installed Offline Language Packs (Bidirectional with English):** French, Spanish, German, Italian, Portuguese, and Chinese work straight out of the box with zero internet connection.
- **Offline Language Pack Manager:** Click the **`+`** button next to the detected language (or **Languages → Manage Offline Languages…**) to download or remove additional bidirectional packs.
- **Pin on Top & Calm Themes:** Keep TranslateKing floating beside your game or browser with the **Pin** button. Switch between **Warm Sepia**, **Classic Light**, and **Dark** under **View → Theme**.
- **Optional Auto-Copy & Clipboard Watch:** Automatically copy your translated reply as you type, or watch your clipboard for copied foreign text.

---

## Open Source & Licences

TranslateKing's own source code is released under the **MIT Licence** (see [LICENSE](LICENSE)).

All bundled engines and offline models are open source, with zero proprietary or NVIDIA CUDA binaries. Full package versions, sources, and licence notes (including `pynput` under LGPLv3) are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

---

## Links

- Website: <https://www.dwbeck.com>
- Companion tools (PasteKing & SpeakKing): <https://www.dwbeck.com/blog/pasteking.html>
- Tip jar (optional): <https://www.paypal.me/dwbeck>
- Jules Webpage: <https://www.dwbeck.com/memorial_website>
