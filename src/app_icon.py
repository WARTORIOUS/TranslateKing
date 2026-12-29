"""Generate a crisp TranslateKing application icon (.png and .ico) using Pillow."""

from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont


def generate_icons(assets_dir: str) -> tuple[str, str]:
    os.makedirs(assets_dir, exist_ok=True)
    png_path = os.path.join(assets_dir, "translateking.png")
    ico_path = os.path.join(assets_dir, "translateking.ico")

    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded emerald/teal badge background
    draw.rounded_rectangle((12, 12, size - 12, size - 12), radius=52, fill="#0f766e", outline="#34d399", width=8)

    # Gold crown emblem along top (King Suite signature)
    crown = [(68, 86), (82, 46), (112, 68), (128, 38), (144, 68), (174, 46), (188, 86)]
    draw.polygon(crown, fill="#f5b942", outline="#fff7d6")
    draw.rounded_rectangle((68, 84, 188, 100), radius=5, fill="#d9941e")

    # Overlapping translation bubbles
    draw.rounded_rectangle((46, 118, 152, 194), radius=18, fill="#ffffff")
    draw.polygon([(70, 192), (88, 192), (62, 214)], fill="#ffffff")

    draw.rounded_rectangle((104, 138, 210, 210), radius=18, fill="#115e59", outline="#a7f3d0", width=4)
    draw.polygon([(176, 208), (194, 208), (198, 228)], fill="#115e59")

    # Crisp glyphs
    try:
        font_lg = ImageFont.truetype("segoeui.ttf", 40)
        font_sm = ImageFont.truetype("segoeui.ttf", 34)
    except Exception:
        font_lg = ImageFont.load_default()
        font_sm = ImageFont.load_default()

    draw.text((84, 154), "A", fill="#0f766e", font=font_lg, anchor="mm")
    draw.text((158, 174), "É", fill="#fef3c7", font=font_sm, anchor="mm")

    img.save(png_path, "PNG")
    img.save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return png_path, ico_path


if __name__ == "__main__":
    base = os.path.dirname(os.path.abspath(__file__))
    print(generate_icons(os.path.join(base, "assets")))
