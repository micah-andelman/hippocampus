"""Put the name and tagline on a render of the brain: makes docs/brand/banner.jpg and social.jpg.

The renders come from the demo (fictional data), drawn at 3200x1280 and 2560x1280 with the brain to the right.
Needs Pillow, and the Bahnschrift and Sitka fonts that ship with Windows.
The title is set in Sitka, like the name in the app; TITLE_AXES is its weight and optical size.

    python tools/make_banner.py banner-raw.png social-raw.png [out-folder]

Without the folder it writes over the pictures in docs/brand.
"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

FONTS = Path("C:/Windows/Fonts")
OUT = Path(__file__).resolve().parent.parent / "docs" / "brand"
PAPER, FOG, COPPER = "#ece8df", "#99948b", "#d6ab62"
TITLE_AXES = [27, 600]                                  # optical size, weight


def face(name, size, axes=None):
    font = ImageFont.truetype(str(FONTS / name), size)
    if axes:
        font.set_variation_by_axes(axes)
    return font


def make(raw, name, size, left, title_size, out=OUT):
    image = Image.open(raw).convert("RGB")
    draw = ImageDraw.Draw(image)
    scale = image.width / size[0]
    px = lambda v: round(v * scale)
    middle = image.height // 2
    title = face("SitkaVF.ttf", px(title_size * 0.92), TITLE_AXES)
    line = face("SitkaVF.ttf", px(title_size * 0.30))
    small = face("bahnschrift.ttf", px(title_size * 0.205), [400, 96])
    x = px(left)
    draw.rectangle([x, middle - px(title_size * 0.98), x + px(title_size * 0.62), middle - px(title_size * 0.98) + px(4)], fill=COPPER)
    draw.text((x - px(3), middle - px(title_size * 0.80)), "Hippocampus", font=title, fill=PAPER)
    draw.text((x, middle + px(title_size * 0.36)), "See, search and review", font=line, fill=PAPER)
    draw.text((x, middle + px(title_size * 0.76)), "what Claude Code remembers.", font=line, fill=PAPER)
    draw.text((x, middle + px(title_size * 1.42)), "Runs on your computer. Nothing is sent by default.", font=small, fill=FOG)
    out.mkdir(parents=True, exist_ok=True)
    image.resize(size, Image.LANCZOS).save(out / name, quality=90, optimize=True)
    print(out / name)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    where = Path(sys.argv[3]).resolve() if len(sys.argv) == 4 else OUT
    make(sys.argv[1], "banner.jpg", (1600, 640), 96, 96, where)
    make(sys.argv[2], "social.jpg", (1280, 640), 72, 84, where)
