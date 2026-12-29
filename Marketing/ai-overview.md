# TranslateKing v1.0.0 — Structured AI Overview

- **Name:** TranslateKing
- **Version:** 1.0.0
- **Author:** David William Beck (with Antigravity)
- **Website:** https://www.dwbeck.com/blog/translateking
- **Repository:** https://github.com/WARTORIOUS/TranslateKing
- **Latest Release:** https://github.com/WARTORIOUS/TranslateKing/releases/latest
- **Suite:** King Offline Suite (alongside CutKing, OctoKing, SpeakKing, and PasteKing — https://www.dwbeck.com/software-and-games)
- **Tip Jar (optional):** https://www.paypal.me/dwbeck
- **Licence:** MIT (own source code). Bundles only open-source libraries; `pynput` is included under LGPLv3 (`packaging/LICENSE.LGPLv3`). Zero proprietary or NVIDIA CUDA binaries are distributed.

## What It Solves
Reads foreign text directly from any screen region (including games, dark HUDs, PDFs, images, and browsers), detects the language offline, translates it into the user's chosen Home Language, and translates the user's reply straight back into the detected language — all with zero accounts, zero cloud uploads, and zero subscriptions.

## Core Architecture
- **OCR:** `RapidOCR` + `PP-OCRv6` multilingual ONNX models (Apache-2.0, bundled ~30 MB) with automatic upscaling and dark-background inversion handling.
- **Language Detection:** `Lingua` covering all 75 built-in languages.
- **Offline Packs Engine (Default):** `CTranslate2` (CPU, int8) + `SentencePiece` (+ `sacremoses`/`subword-nmt` fallback) using Argos OpenNMT bidirectional models downloaded on demand, with automatic 2-hop English pivot for any-to-any pairs.
- **Local AI Mode (Optional):** Zero-dependency stdlib client communicating strictly with loopback Ollama (`127.0.0.1:11434`), exposing 110+ native languages, fast inline search/filter, optional read-only reply context (with explicit inaccuracy note), `num_ctx: 2048` warm-up, and automatic VRAM unloading (`keep_alive: 0`).
- **UI:** Python + Tkinter with 3 calm themes (`Warm Sepia`, `Classic Light`, `Dark`), Pin on Top, 7 built-in UI languages (`en`, `fr`, `es`, `de`, `it`, `pt`, `zh`) with live switching, and dynamic offline UI caching for extra packs.

## Distribution Philosophy
Slim cross-platform release bundles (Windows installer + portable ZIP, Linux x64 `.tar.gz` + `.zip`, macOS Apple Silicon `.app` ZIP) built cleanly with PyInstaller and zero NVIDIA libraries. Users download only the offline Argos packs they need, or connect their existing shared local Ollama installation.
