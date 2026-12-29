"""Optional local Ollama LLM translation engine (100% stdlib, zero extra dependencies).

Communicates strictly with localhost (loopback) so TranslateKing remains offline
and private. Supports detection, starting the daemon, downloading/removing
models, warm-up, VRAM unloading, and context-aware direct any-to-any
translation.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from typing import Callable

try:
    from .translator_engine import get_language_name
except ImportError:
    from translator_engine import get_language_name

OLLAMA_DEFAULT_URL = "http://127.0.0.1:11434"
OLLAMA_WINDOWS_INSTALLER_URL = "https://ollama.com/download/OllamaSetup.exe"
OLLAMA_DOWNLOAD_PAGE_URL = "https://ollama.com/download"
OLLAMA_LIBRARY_URL = "https://ollama.com/library"

RECOMMENDED_LLM_MODELS: list[dict[str, str]] = [
    {
        "name": "qwen3:4b-instruct",
        "size_hint": "2.5 GB",
        "tier": "Fast",
        "desc": "Fast & gaming-friendly, 100+ languages",
    },
    {
        "name": "qwen3.5:4b",
        "size_hint": "3.2 GB",
        "tier": "Fast",
        "desc": "Fast multilingual with strong slang & context",
    },
    {
        "name": "gemma4:12b",
        "size_hint": "7.7 GB",
        "tier": "Quality",
        "desc": "High quality for 12 GB VRAM, 140+ languages",
    },
    {
        "name": "qwen2.5:3b",
        "size_hint": "1.9 GB",
        "tier": "Light",
        "desc": "Ultra-lightweight for laptops / low RAM",
    },
    {
        "name": "gemma3:4b",
        "size_hint": "3.3 GB",
        "tier": "Balanced",
        "desc": "Compact general multilingual model",
    },
    {
        "name": "qwen2.5:7b",
        "size_hint": "4.7 GB",
        "tier": "Balanced",
        "desc": "Strong all-round 7B multilingual model",
    },
]

_RECOMMENDED_BY_NAME: dict[str, dict[str, str]] = {
    item["name"].lower(): item for item in RECOMMENDED_LLM_MODELS
}

_PREFERRED_DEFAULT_ORDER: tuple[str, ...] = (
    "qwen3:4b-instruct",
    "qwen3.5:4b",
    "gemma4:12b",
    "gemma3:4b",
    "qwen2.5:3b",
    "qwen2.5:7b",
)

_EMBED_HINTS: tuple[str, ...] = (
    "embed",
    "nomic-bert",
    "bge-",
    "mxbai",
    "minilm",
    "bert",
)

_EXPERIMENTAL_MODELS: frozenset[str] = frozenset({
    "pearch",
    "charles_ai",
    "daves-special-llm",
    "nemotron-3-nano-local",
})

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _base_model_name(name: str) -> str:
    return (name or "").strip().lower().split(":", 1)[0]


def _is_embedding_model(name: str, family: str = "") -> bool:
    hay = f"{name} {family}".lower()
    return any(hint in hay for hint in _EMBED_HINTS)


def _is_experimental_model(name: str) -> bool:
    return _base_model_name(name) in _EXPERIMENTAL_MODELS


def clean_translation_output(raw_output: str, source_text: str) -> str:
    """Strip stray <think> blocks and matching outer quotes added by LLMs."""
    text = _THINK_BLOCK_RE.sub("", raw_output or "")
    # Defensive handling for an unclosed trailing <think> tag
    if "<think>" in text.lower():
        idx = text.lower().find("<think>")
        text = text[:idx]
    text = text.strip()
    if not text:
        return ""

    src_trimmed = (source_text or "").strip()
    quote_pairs = [('"', '"'), ("“", "”"), ("«", "»"), ("'", "'")]
    for open_q, close_q in quote_pairs:
        if (
            len(text) >= 2
            and text.startswith(open_q)
            and text.endswith(close_q)
            and not (len(src_trimmed) >= 2 and src_trimmed.startswith(open_q) and src_trimmed.endswith(close_q))
        ):
            inner = text[len(open_q):-len(close_q)].strip()
            if inner:
                text = inner
            break
    return text.strip()


class OllamaError(RuntimeError):
    """Raised when local Ollama fails or is unreachable."""


class OllamaTranslator:
    """Zero-dependency client for a local loopback Ollama daemon."""

    def __init__(self, base_url: str | None = None) -> None:
        self._explicit_url = base_url

    def get_base_url(self) -> str:
        """Return a safe loopback Ollama base URL (respects local OLLAMA_HOST)."""
        raw = (self._explicit_url or os.environ.get("OLLAMA_HOST") or "").strip()
        if not raw:
            return OLLAMA_DEFAULT_URL

        if "://" not in raw:
            raw = f"http://{raw}"
        parsed = urllib.parse.urlparse(raw)
        host = (parsed.hostname or "127.0.0.1").lower()
        port = parsed.port or 11434

        if host == "0.0.0.0":
            host = "127.0.0.1"
        elif host not in _LOOPBACK_HOSTS:
            # Enforce loopback-only to keep TranslateKing 100% offline & private
            return OLLAMA_DEFAULT_URL

        scheme = parsed.scheme if parsed.scheme in ("http", "https") else "http"
        if host == "::1":
            return f"{scheme}://[::1]:{port}"
        return f"{scheme}://{host}:{port}"

    def find_ollama_binary(self) -> str:
        """Locate the ollama executable if installed on this machine."""
        found = shutil.which("ollama")
        if found:
            return found
        if sys.platform == "win32":
            local_app = os.environ.get("LOCALAPPDATA", "")
            if local_app:
                cand = os.path.join(local_app, "Programs", "Ollama", "ollama.exe")
                if os.path.isfile(cand):
                    return cand
        return ""

    def get_models_dir(self, custom_dir: str = "") -> str:
        """Return the effective local Ollama models directory."""
        if custom_dir and custom_dir.strip():
            return custom_dir.strip()
        env_dir = (os.environ.get("OLLAMA_MODELS") or "").strip()
        if env_dir:
            return env_dir
        return os.path.join(os.path.expanduser("~"), ".ollama", "models")

    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        timeout: float = 2.0,
    ) -> dict:
        url = f"{self.get_base_url()}{path}"
        data = None
        headers: dict[str, str] = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                return json.loads(body) if body.strip() else {}
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
                parsed = json.loads(err_body)
                detail = parsed.get("error", err_body)
            except Exception:
                detail = str(exc)
            raise OllamaError(f"Ollama HTTP {exc.code}: {detail}") from exc
        except Exception as exc:
            raise OllamaError(f"Ollama unavailable: {exc}") from exc

    def get_status(self, timeout: float = 1.5) -> dict:
        """Return status dict: state ('connected'|'stopped'|'not_installed'), version, binary, url."""
        url = self.get_base_url()
        binary = self.find_ollama_binary()
        try:
            data = self._request_json("GET", "/api/version", timeout=timeout)
            return {
                "state": "connected",
                "version": str(data.get("version", "")),
                "binary": binary,
                "url": url,
            }
        except Exception:
            return {
                "state": "stopped" if binary else "not_installed",
                "version": "",
                "binary": binary,
                "url": url,
            }

    def start_service(self, custom_models_dir: str = "", wait_seconds: float = 8.0) -> tuple[bool, str]:
        """Start `ollama serve` in the background and wait for it to answer."""
        if self.get_status(timeout=1.0)["state"] == "connected":
            return (True, "Ollama is already running")
        binary = self.find_ollama_binary()
        if not binary:
            return (False, "Ollama executable not found")

        env = os.environ.copy()
        if custom_models_dir and custom_models_dir.strip():
            os.makedirs(custom_models_dir.strip(), exist_ok=True)
            env["OLLAMA_MODELS"] = custom_models_dir.strip()

        kwargs: dict = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "env": env,
            "close_fds": True,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        else:
            kwargs["start_new_session"] = True

        try:
            subprocess.Popen([binary, "serve"], **kwargs)
        except Exception as exc:
            return (False, f"Failed to start Ollama: {exc}")

        deadline = time.monotonic() + max(1.0, wait_seconds)
        while time.monotonic() < deadline:
            if self.get_status(timeout=1.0)["state"] == "connected":
                return (True, "Ollama started")
            time.sleep(0.4)
        return (False, "Timed out waiting for Ollama to start")

    def download_and_launch_installer(
        self,
        dest_dir: str,
        progress_cb: Callable[[str, float], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[bool, str]:
        """Download OllamaSetup.exe on Windows and launch it, or open download page elsewhere."""
        if sys.platform != "win32":
            webbrowser.open(OLLAMA_DOWNLOAD_PAGE_URL)
            return (True, "Opened Ollama download page in browser")

        os.makedirs(dest_dir, exist_ok=True)
        out_path = os.path.join(dest_dir, "OllamaSetup.exe")
        tmp_path = out_path + ".part"
        try:
            req = urllib.request.Request(OLLAMA_WINDOWS_INSTALLER_URL, method="GET")
            with urllib.request.urlopen(req, timeout=30) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                with open(tmp_path, "wb") as fp:
                    while True:
                        if cancel_event and cancel_event.is_set():
                            fp.close()
                            if os.path.isfile(tmp_path):
                                os.remove(tmp_path)
                            return (False, "Installer download cancelled")
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        fp.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb:
                            frac = min(1.0, downloaded / total) if total > 0 else 0.0
                            mb_done = downloaded / (1024 * 1024)
                            if total > 0:
                                mb_tot = total / (1024 * 1024)
                                progress_cb(f"Downloading OllamaSetup.exe ({mb_done:.1f} / {mb_tot:.1f} MB)…", frac)
                            else:
                                progress_cb(f"Downloading OllamaSetup.exe ({mb_done:.1f} MB)…", frac)
            os.replace(tmp_path, out_path)
            if progress_cb:
                progress_cb("Launching Ollama installer…", 1.0)
            os.startfile(out_path)  # type: ignore[attr-defined]
            return (True, f"Launched {out_path}")
        except Exception as exc:
            if os.path.isfile(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
            return (False, f"Installer download failed: {exc}")

    def list_models(self, include_experimental: bool = True, timeout: float = 2.0) -> list[dict]:
        """List installed Ollama models, excluding embedding-only models."""
        data = self._request_json("GET", "/api/tags", timeout=timeout)
        raw_models = data.get("models") or []
        results: list[dict] = []

        for item in raw_models:
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            details = item.get("details") or {}
            family = str(details.get("family") or "")
            if _is_embedding_model(name, family):
                continue
            experimental = _is_experimental_model(name)
            if experimental and not include_experimental:
                continue
            size_bytes = int(item.get("size") or 0)
            results.append(
                {
                    "name": name,
                    "size_bytes": size_bytes,
                    "size_gb": round(size_bytes / (1024 ** 3), 2),
                    "family": family,
                    "parameter_size": str(details.get("parameter_size") or ""),
                    "quantization": str(details.get("quantization_level") or ""),
                    "recommended": name.lower() in _RECOMMENDED_BY_NAME,
                    "experimental": experimental,
                }
            )

        def _sort_key(m: dict) -> tuple[int, int, str]:
            lname = m["name"].lower()
            if lname in _PREFERRED_DEFAULT_ORDER:
                return (0, _PREFERRED_DEFAULT_ORDER.index(lname), lname)
            if m["recommended"]:
                return (1, 0, lname)
            if not m["experimental"]:
                return (2, 0, lname)
            return (3, 0, lname)

        results.sort(key=_sort_key)
        return results

    def pick_default_model(self, models: list[dict]) -> str:
        """Choose the best installed translation model automatically."""
        if not models:
            return ""
        by_lower = {m["name"].lower(): m["name"] for m in models}
        for preferred in _PREFERRED_DEFAULT_ORDER:
            if preferred in by_lower:
                return by_lower[preferred]
        for m in models:
            if not m.get("experimental") and not _is_experimental_model(m["name"]):
                return m["name"]
        return models[0]["name"]

    def get_running_models(self, timeout: float = 1.5) -> list[dict]:
        """Return currently loaded models and VRAM usage from GET /api/ps."""
        try:
            data = self._request_json("GET", "/api/ps", timeout=timeout)
        except Exception:
            return []
        running: list[dict] = []
        for item in data.get("models") or []:
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            vram_bytes = int(item.get("size_vram") or 0)
            size_bytes = int(item.get("size") or 0)
            running.append(
                {
                    "name": name,
                    "size_vram_gb": round(vram_bytes / (1024 ** 3), 2),
                    "size_gb": round(size_bytes / (1024 ** 3), 2),
                }
            )
        return running

    def warm_up(self, model: str, keep_alive: str = "10m", timeout: float = 120.0) -> tuple[bool, int, str]:
        """Pre-load a model into VRAM/RAM so the first translation feels instant."""
        name = (model or "").strip()
        if not name:
            return (False, 0, "No model selected")
        t0 = time.perf_counter()
        try:
            self._request_json(
                "POST",
                "/api/chat",
                payload={
                    "model": name,
                    "messages": [],
                    "stream": False,
                    "keep_alive": keep_alive,
                    # Match translate()'s context window so Ollama never allocates a massive default KV cache (e.g. 262k tokens)
                    "options": {"num_ctx": 2048},
                },
                timeout=timeout,
            )
            return (True, int((time.perf_counter() - t0) * 1000), "")
        except Exception as exc:
            return (False, int((time.perf_counter() - t0) * 1000), str(exc))

    def unload_model(self, model: str, timeout: float = 3.0) -> bool:
        """Ask Ollama to immediately unload a model (keep_alive: 0) to free VRAM."""
        name = (model or "").strip()
        if not name:
            return True
        try:
            self._request_json(
                "POST",
                "/api/chat",
                payload={
                    "model": name,
                    "messages": [],
                    "stream": False,
                    "keep_alive": 0,
                },
                timeout=timeout,
            )
            return True
        except Exception:
            return False

    def pull_model(
        self,
        model: str,
        progress_cb: Callable[[str, float], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[bool, str]:
        """Download a model via streaming NDJSON POST /api/pull."""
        name = (model or "").strip()
        if not name:
            return (False, "Please enter a model name")
        url = f"{self.get_base_url()}/api/pull"
        data = json.dumps({"name": name, "stream": True}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                for raw_line in resp:
                    if cancel_event and cancel_event.is_set():
                        return (False, "Download cancelled")
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if obj.get("error"):
                        return (False, str(obj["error"]))
                    status = str(obj.get("status") or "Downloading…")
                    total = float(obj.get("total") or 0)
                    done = float(obj.get("completed") or 0)
                    frac = min(1.0, done / total) if total > 0 else (1.0 if status == "success" else 0.0)
                    if progress_cb:
                        if total > 0:
                            mb_d = done / (1024 * 1024)
                            mb_t = total / (1024 * 1024)
                            progress_cb(f"{status} ({mb_d:.0f} / {mb_t:.0f} MB)", frac)
                        else:
                            progress_cb(status, frac)
                    if status == "success":
                        return (True, f"Installed {name}")
            return (True, f"Installed {name}")
        except Exception as exc:
            return (False, f"Pull failed: {exc}")

    def delete_model(self, model: str, timeout: float = 15.0) -> tuple[bool, str]:
        """Delete a downloaded model from local Ollama storage."""
        name = (model or "").strip()
        if not name:
            return (False, "No model selected")
        try:
            self._request_json(
                "DELETE",
                "/api/delete",
                payload={"name": name},
                timeout=timeout,
            )
            return (True, f"Removed {name}")
        except Exception as exc:
            return (False, str(exc))

    def translate(
        self,
        text: str,
        from_code: str,
        to_code: str,
        model: str,
        keep_alive: str = "10m",
        timeout: float = 90.0,
        context_incoming: str = "",
    ) -> tuple[str, int]:
        """Translate text directly via local Ollama with strict output constraints."""
        raw = (text or "").strip()
        if not raw:
            return ("", 0)
        fc = (from_code or "").lower()
        tc = (to_code or "").lower()
        if fc and fc == tc:
            return (raw, 0)
        name = (model or "").strip()
        if not name:
            raise OllamaError("No Ollama model selected")

        src_name = get_language_name(fc) if fc else "the detected source language"
        dst_name = get_language_name(tc) if tc else "English"

        system_prompt = (
            f"You are an expert, natural translator. Translate the user's text directly from {src_name} "
            f"into {dst_name}. Preserve the exact meaning, tone, idioms, slang, gaming chat terms, "
            f"and line breaks. Smoothly understand minor OCR typos if present. "
            f"Output ONLY the translated text with no quotes, explanations, notes, or extra commentary."
        )

        ctx = (context_incoming or "").strip()
        if ctx:
            ctx = ctx[:400].replace("\r", " ").strip()
            system_prompt += (
                "\n\nOptional read-only context from the message being replied to "
                "(use only to match tone, formality such as casual vs polite pronouns, and topic — "
                "this context may come from OCR or an earlier capture and may be inaccurate or unrelated; "
                "do NOT translate, repeat, or answer this context, ONLY translate the user's message below):\n"
                f"{ctx}"
            )

        payload = {
            "model": name,
            "stream": False,
            "think": False,
            "keep_alive": keep_alive,
            "options": {
                "temperature": 0.15,
                "top_p": 0.9,
                "num_ctx": 2048,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": raw},
            ],
        }

        t0 = time.perf_counter()
        resp = self._request_json("POST", "/api/chat", payload=payload, timeout=timeout)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        msg = resp.get("message") or {}
        content = str(msg.get("content") or "")
        cleaned = clean_translation_output(content, raw)
        if not cleaned:
            raise OllamaError("Ollama returned an empty translation")
        return (cleaned, elapsed_ms)
