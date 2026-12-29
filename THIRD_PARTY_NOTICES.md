# Third-Party Notices

TranslateKing's own source code is released under the **MIT Licence** (see [LICENSE](LICENSE)).

All runtime libraries and offline models used by TranslateKing are **open source** and contain **zero proprietary, closed-source, or NVIDIA CUDA binaries**.

---

## Key Note on Redistribution

- **Permissive (MIT, Apache-2.0, BSD, MPL-2.0):** Almost every dependency below can be freely used, modified, and redistributed (keeping copyright notices).
- **`pynput` (LGPLv3):** Used solely for optional global keyboard hotkeys (`Ctrl+Alt+T` and `Ctrl+Alt+C`). Full licence text is included in [packaging/LICENSE.LGPLv3](packaging/LICENSE.LGPLv3). LGPLv3 permits open-source and commercial redistribution as long as users are told `pynput` is included under LGPLv3 and can replace/modify the library.
- **No GPLv2/v3-only code** and **no NVIDIA proprietary DLLs** are required or bundled. Packaged release builds explicitly strip `cudnn64_9.dll` and any other CUDA/cuDNN/cuBLAS libraries at build time and verify the bundle with `packaging/verify_bundle_clean.py`.
- **Ollama (Optional External Tool, MIT Licence):** TranslateKing connects only to a user-installed local Ollama daemon on `127.0.0.1` when Local AI Mode is enabled. Zero Ollama binaries or LLM weights are bundled.

---

## Installed Python Packages (Verified from `.venv`)

| Package | Version | Licence | Source |
| --- | --- | --- | --- |
| certifi | 2026.11.20 | MPL-2.0 | https://github.com/certifi/python-certifi |
| charset-normalizer | 3.5.3 | MIT | https://pypi.org/project/charset-normalizer/ |
| click | 8.5.1 | BSD-3-Clause | https://github.com/pallets/click/ |
| cloudpickle | 3.1.3 | BSD-3-Clause | https://github.com/cloudpipe/cloudpickle |
| colorama | 0.4.6 | BSD License | https://github.com/tartley/colorama |
| colorlog | 6.12.0 | MIT License | https://github.com/borntyping/python-colorlog |
| ctranslate2 | 4.9.5 | MIT | https://github.com/OpenNMT/CTranslate2 |
| flatbuffers | 26.12.11 | Apache-2.0 | https://github.com/google/flatbuffers |
| idna | 3.22 | BSD-3-Clause | https://github.com/kjd/idna |
| iniconfig | 2.3.1 | MIT | https://github.com/pytest-dev/iniconfig |
| joblib | 1.6.0 | BSD-3-Clause | https://joblib.readthedocs.io |
| lingua-language-detector | 2.2.0 | Apache-2.0 | https://github.com/pemistahl/lingua-py |
| mock | 5.2.0 | BSD License | https://github.com/testing-cabal/mock |
| mss | 10.2.0 | MIT License | https://github.com/BoboTiG/python-mss |
| numpy | 2.6.0 | BSD-3-Clause AND 0BSD AND MIT AND CC0-1.0 | https://numpy.org |
| omegaconf | 2.4.0 | BSD License | https://github.com/hydra-ecosystem/omegaconf |
| onnxruntime | 1.32.0 | MIT License | https://onnxruntime.ai |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | https://github.com/opencv/opencv-python |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pillow | 13.0.0 | MIT-CMU | https://python-pillow.org |
| pluggy | 1.7.0 | MIT | https://github.com/pytest-dev/pluggy |
| protobuf | 7.37.1 | BSD-3-Clause | https://developers.google.com/protocol-buffers/ |
| pyclipper | 1.4.0 | MIT | https://github.com/fonttools/pyclipper |
| Pygments | 2.21.1 | BSD-2-Clause | https://pygments.org |
| pynput | 1.8.2 | LGPLv3 | https://github.com/moses-palmer/pynput |
| pytest | 9.2.0 | MIT | https://docs.pytest.org/en/latest/ |
| PyYAML | 6.0.5 | MIT | https://pypi.org/project/PyYAML/ |
| rapidocr | 3.10.1 | Apache-2.0 | https://pypi.org/project/rapidocr/ |
| regex | 2026.12.31 | Apache-2.0 AND CNRI-Python | https://github.com/mrabarnett/mrab-regex |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| sacremoses | 0.2.0 | MIT License | https://github.com/hplt-project/sacremoses |
| sentencepiece | 0.2.3 | Apache-2.0 | https://github.com/google/sentencepiece |
| shapely | 2.2.0 | BSD-3-Clause | https://github.com/shapely/shapely |
| six | 1.17.0 | MIT | https://github.com/benjaminp/six |
| subword-nmt | 0.3.8 | MIT | https://github.com/rsennrich/subword-nmt |
| tqdm | 4.70.2 | MPL-2.0 AND MIT | https://tqdm.github.io |
| urllib3 | 2.8.1 | MIT | https://pypi.org/project/urllib3/ |

*(Note: `pytest`, `iniconfig`, `pluggy`, `Pygments`, and `colorama` are development/test tools only and do not need to be shipped in end-user builds.)*

---

## Offline Models & Data

- **RapidOCR / PaddleOCR PP-OCRv6 Multilingual ONNX Models** (`multi_PP-OCRv6_det_small`, `multi_PP-OCRv6_rec_small`, plus optional per-script `PP-OCRv5` models): Apache-2.0 Licence. Downloaded by RapidOCR on first capture and cached locally for offline use. Source: <https://github.com/RapidAI/RapidOCR> / <https://github.com/PaddlePaddle/PaddleOCR>.
- **Argos OpenNMT / OPUS-MT Translation Models** (`models/argos/`): Open-source models published through the Argos Translate package index (<https://github.com/argosopentech/argospm-index>). Individual model archives include a `README.md` documenting original corpus/model attribution (typically MIT / CC-BY).
  - Note: `es->en` is pinned to `translate-es_en-1_0.argosmodel` (SentencePiece, 83 MB) because the newer v1.9 BPE build produces invalid output under CTranslate2 4.x.
- **Lingua Language Models**: Bundled inside `lingua-language-detector` (Apache-2.0).
- **Ollama (Optional Local AI Integration)**: MIT Licence (<https://github.com/ollama/ollama>). Zero Ollama binaries or model weights are bundled inside TranslateKing; users can optionally install Ollama and download open-weight models into their shared local Ollama folder.
- **Python & Tkinter**: Python Software Foundation Licence (PSF).
