"""Screen region snip overlay (multi-monitor safe via mss) and global hotkeys."""

from __future__ import annotations

import threading
import tkinter as tk
from typing import Callable

import mss
from PIL import Image, ImageEnhance, ImageTk


def capture_virtual_screen() -> tuple[Image.Image, dict]:
    """Capture the full virtual desktop across all monitors as an RGB PIL Image."""
    with mss.mss() as sct:
        mon = dict(sct.monitors[0])
        shot = sct.grab(mon)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        return img, mon


class ScreenSnipOverlay:
    """Borderless fullscreen selection overlay.

    Freezes the screen with a gentle dark tint, lets the user drag a bright
    selection box over any game/app/browser text, and invokes on_captured(crop)
    immediately on mouse release.
    """

    def __init__(
        self,
        parent: tk.Tk,
        on_captured: Callable[[Image.Image], None],
        on_cancelled: Callable[[], None] | None = None,
        hide_parent: bool = True,
        accent_color: str = "#10b981",
        hint_text: str | None = None,
    ) -> None:
        self.parent = parent
        self.on_captured = on_captured
        self.on_cancelled = on_cancelled
        self.hide_parent = hide_parent
        self.accent_color = accent_color
        self.hint_text = hint_text or "Drag over text and release to translate  •  Esc or Right-Click to cancel"

        self._parent_was_visible = True
        self._full_img: Image.Image | None = None
        self._dim_photo: ImageTk.PhotoImage | None = None
        self._crop_photo: ImageTk.PhotoImage | None = None
        self._overlay: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None

        self._start_x = 0
        self._start_y = 0
        self._dragging = False
        self._finished = False

        self._rect_id = None
        self._bright_id = None
        self._badge_bg_id = None
        self._badge_text_id = None

    def start(self) -> None:
        if self.hide_parent:
            try:
                self._parent_was_visible = self.parent.state() != "withdrawn"
                if self._parent_was_visible:
                    self.parent.withdraw()
            except Exception:
                self._parent_was_visible = False
            # Give Windows compositor a brief moment to remove the window before grabbing
            self.parent.after(140, self._open_overlay)
        else:
            self._open_overlay()

    def _restore_parent(self) -> None:
        if self.hide_parent and self._parent_was_visible:
            try:
                self.parent.deiconify()
                self.parent.lift()
            except Exception:
                pass

    def _open_overlay(self) -> None:
        try:
            full_img, mon = capture_virtual_screen()
        except Exception:
            self._restore_parent()
            if self.on_cancelled:
                self.on_cancelled()
            return

        self._full_img = full_img
        dim_img = ImageEnhance.Brightness(full_img).enhance(0.52)

        top = tk.Toplevel(self.parent)
        self._overlay = top
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.configure(bg="black", cursor="crosshair")
        top.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")

        canvas = tk.Canvas(
            top,
            width=mon["width"],
            height=mon["height"],
            highlightthickness=0,
            bd=0,
            bg="black",
            cursor="crosshair",
        )
        canvas.pack(fill="both", expand=True)
        self._canvas = canvas

        self._dim_photo = ImageTk.PhotoImage(dim_img, master=top)
        canvas.create_image(0, 0, anchor="nw", image=self._dim_photo)

        # Helpful banner centred near top of primary screen (auto-sized for translated hints)
        hint_x = min(mon["width"] // 2, 960)
        text_id = canvas.create_text(
            hint_x, 40,
            text=self.hint_text,
            fill="#f3f4f6",
            font=("Segoe UI", 11, "bold"),
        )
        bbox = canvas.bbox(text_id)
        if bbox:
            pad_x, pad_y = 22, 10
            rect_id = canvas.create_rectangle(
                bbox[0] - pad_x, bbox[1] - pad_y, bbox[2] + pad_x, bbox[3] + pad_y,
                fill="#141820", outline=self.accent_color, width=2,
            )
            canvas.tag_lower(rect_id, text_id)
        else:
            rect_id = canvas.create_rectangle(
                hint_x - 270, 22, hint_x + 270, 58,
                fill="#141820", outline=self.accent_color, width=2,
            )
            canvas.tag_lower(rect_id, text_id)

        canvas.bind("<ButtonPress-1>", self._on_press)
        canvas.bind("<B1-Motion>", self._on_drag)
        canvas.bind("<ButtonRelease-1>", self._on_release)
        canvas.bind("<Button-3>", self._cancel)
        top.bind("<Escape>", self._cancel)
        top.focus_force()
        top.grab_set()

    def _on_press(self, event: tk.Event) -> None:
        self._start_x = int(event.x)
        self._start_y = int(event.y)
        self._dragging = True

    def _on_drag(self, event: tk.Event) -> None:
        if not self._dragging or self._canvas is None or self._full_img is None or self._overlay is None:
            return
        x1 = max(0, min(self._start_x, int(event.x)))
        y1 = max(0, min(self._start_y, int(event.y)))
        x2 = min(self._full_img.width, max(self._start_x, int(event.x)))
        y2 = min(self._full_img.height, max(self._start_y, int(event.y)))

        if x2 - x1 < 4 or y2 - y1 < 4:
            return

        # Show bright un-dimmed pixels inside the active drag rectangle
        bright_crop = self._full_img.crop((x1, y1, x2, y2))
        self._crop_photo = ImageTk.PhotoImage(bright_crop, master=self._overlay)
        if self._bright_id is None:
            self._bright_id = self._canvas.create_image(x1, y1, anchor="nw", image=self._crop_photo)
        else:
            self._canvas.coords(self._bright_id, x1, y1)
            self._canvas.itemconfig(self._bright_id, image=self._crop_photo)

        if self._rect_id is None:
            self._rect_id = self._canvas.create_rectangle(x1, y1, x2, y2, outline=self.accent_color, width=2)
        else:
            self._canvas.coords(self._rect_id, x1, y1, x2, y2)

        label = f"{x2 - x1} × {y2 - y1} px"
        by = max(24, y1 - 14)
        bx = x1 + 48
        if self._badge_bg_id is None:
            self._badge_bg_id = self._canvas.create_rectangle(
                bx - 48, by - 12, bx + 48, by + 12, fill="#111827", outline=self.accent_color, width=1
            )
            self._badge_text_id = self._canvas.create_text(
                bx, by, text=label, fill="#ffffff", font=("Segoe UI", 9, "bold")
            )
        else:
            self._canvas.coords(self._badge_bg_id, bx - 48, by - 12, bx + 48, by + 12)
            self._canvas.coords(self._badge_text_id, bx, by)
            self._canvas.itemconfig(self._badge_text_id, text=label)

    def _close_overlay(self) -> None:
        if self._overlay is not None:
            try:
                self._overlay.grab_release()
            except Exception:
                pass
            try:
                self._overlay.destroy()
            except Exception:
                pass
            self._overlay = None
        self._dim_photo = None
        self._crop_photo = None

    def _on_release(self, event: tk.Event) -> None:
        if self._finished or not self._dragging or self._full_img is None:
            return
        self._finished = True
        self._dragging = False

        x1 = max(0, min(self._start_x, int(event.x)))
        y1 = max(0, min(self._start_y, int(event.y)))
        x2 = min(self._full_img.width, max(self._start_x, int(event.x)))
        y2 = min(self._full_img.height, max(self._start_y, int(event.y)))

        crop = self._full_img.crop((x1, y1, x2, y2)) if (x2 - x1 >= 8 and y2 - y1 >= 8) else None
        self._close_overlay()
        self._restore_parent()

        if crop is not None:
            self.on_captured(crop)
        elif self.on_cancelled:
            self.on_cancelled()

    def _cancel(self, _event: tk.Event | None = None) -> None:
        if self._finished:
            return
        self._finished = True
        self._dragging = False
        self._close_overlay()
        self._restore_parent()
        if self.on_cancelled:
            self.on_cancelled()


def format_hotkey_label(pynput_combo: str) -> str:
    """Turn '<ctrl>+<alt>+t' into 'Ctrl+Alt+T' for display."""
    if not pynput_combo:
        return ""
    parts = [p.strip().strip("<>") for p in pynput_combo.split("+") if p.strip()]
    mapping = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "cmd": "Win", "win": "Win"}
    return "+".join(mapping.get(p.lower(), p.upper() if len(p) == 1 else p.title()) for p in parts)


class GlobalHotkeyManager:
    """Non-admin global hotkeys running in a daemon thread via pynput."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self._listener = None
        self._lock = threading.Lock()
        self.last_error = ""

    def start(self, bindings: dict[str, Callable[[], None]]) -> bool:
        self.stop()
        if not bindings:
            return True
        try:
            from pynput import keyboard

            wrapped = {}
            for combo, callback in bindings.items():
                if not combo or not combo.strip():
                    continue
                wrapped[combo.strip()] = (lambda cb=callback: self.root.after(0, cb))

            if not wrapped:
                return True

            listener = keyboard.GlobalHotKeys(wrapped)
            listener.daemon = True
            listener.start()
            with self._lock:
                self._listener = listener
                self.last_error = ""
            return True
        except Exception as exc:
            with self._lock:
                self._listener = None
                self.last_error = str(exc)
            return False

    def stop(self) -> None:
        with self._lock:
            listener = self._listener
            self._listener = None
        if listener is not None:
            try:
                listener.stop()
            except Exception:
                pass
