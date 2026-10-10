"""
Regenerates every SmartGEO logo asset in frontend/public from the source artwork.

    python brand/build-logo-assets.py        # run from the repo root

The source is black ink on off-white paper with a soft vignette, so a flat
threshold leaves either grey fringing or a ghost of the paper. Instead the paper
level is estimated per-pixel (dilate until the ink disappears, then blur) and the
ink is keyed against that estimate. The result is recoloured to solid white with
a real alpha channel, which is what drops cleanly onto --c-body.
"""

import numpy as np
from PIL import Image, ImageFilter

SRC = "brand/smartgeo-source-light.png"
OUT = "frontend/public"
INK = 28.0        # luminance the darkest ink actually reaches
FLOOR = 0.14      # alpha below this is paper grain, not artwork
PAD = 6


def keyed():
    im = Image.open(SRC).convert("RGB")
    # Upscale before keying so the alpha edge stays smooth when rendered small.
    im = im.resize((im.width * 3, im.height * 3), Image.LANCZOS)
    lum = im.convert("L")

    bg = lum.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MaxFilter(9))
    bg = bg.filter(ImageFilter.GaussianBlur(90))

    l = np.asarray(lum, dtype=np.float32)
    b = np.asarray(bg, dtype=np.float32)

    a = np.clip((b - l) / np.maximum(b - INK, 1.0), 0.0, 1.0)
    a = np.clip((a - FLOOR) / (1.0 - FLOOR), 0.0, 1.0)

    alpha = (a * 255.0 + 0.5).astype(np.uint8)
    white = np.full(l.shape + (3,), 255, dtype=np.uint8)
    return Image.fromarray(np.dstack([white, alpha]), "RGBA")


def trim(im, pad=PAD):
    box = im.split()[-1].point(lambda v: 255 if v > 8 else 0).getbbox()
    x0, y0, x1, y1 = box
    return im.crop((max(0, x0 - pad), max(0, y0 - pad), min(im.width, x1 + pad), min(im.height, y1 + pad)))


def widest_horizontal_gap(im):
    rows = (np.asarray(im.split()[-1], dtype=np.float32) > 12).sum(axis=1)
    nz = np.nonzero(rows)[0]
    gaps, run = [], None
    for y in range(nz[0], nz[-1] + 1):
        if rows[y] == 0:
            run = y if run is None else run
        elif run is not None:
            gaps.append((run, y))
            run = None
    top, bottom = max(gaps, key=lambda g: g[1] - g[0])
    return (top + bottom) // 2


def square(glyph, size, pad_ratio, bg=None):
    inner = int(size * (1 - pad_ratio * 2))
    s = inner / max(glyph.width, glyph.height)
    g = glyph.resize((max(1, round(glyph.width * s)), max(1, round(glyph.height * s))), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), bg or (0, 0, 0, 0))
    canvas.paste(g, ((size - g.width) // 2, (size - g.height) // 2), g)
    return canvas


lockup = trim(keyed())
lockup.save(f"{OUT}/smartgeo-lockup.png")

# Split SMARTGEO off "AI TECHNOLOGIES" at the widest blank band.
wordmark = trim(lockup.crop((0, 0, lockup.width, widest_horizontal_gap(lockup))))
wordmark.save(f"{OUT}/smartgeo-wordmark.png")

# The E alone, cut at the first blank column run wide enough to be a letter gap.
cols = (np.asarray(wordmark.split()[-1], dtype=np.float32) > 12).sum(axis=0)
runs, start = [], None
for x, v in enumerate(cols):
    if v == 0 and start is None:
        start = x
    elif v > 0 and start is not None:
        runs.append((start, x))
        start = None
mark = trim(wordmark.crop((0, 0, next(b for a, b in runs if b - a > 40), wordmark.height)))
mark.save(f"{OUT}/smartgeo-mark.png")

square(mark, 512, 0.16).save(f"{OUT}/icon.png")
square(mark, 32, 0.14).save(f"{OUT}/icon-dark-32x32.png")
# iOS ignores alpha on the touch icon, so plate it on the body colour.
square(mark, 180, 0.20, (8, 9, 12, 255)).convert("RGB").save(f"{OUT}/apple-icon.png")

# Ink-on-transparent twin, for the few light surfaces the brand touches -
# chiefly the transactional email template, which is intentionally not dark.
ink = square(mark, 32, 0.14)
Image.merge("RGBA", (*(Image.new("L", ink.size, 8),) * 3, ink.split()[-1])).save(
    f"{OUT}/icon-light-32x32.png"
)

for name, im in [("lockup", lockup), ("wordmark", wordmark), ("mark", mark)]:
    print(f"{name:9} {im.width}x{im.height}")
