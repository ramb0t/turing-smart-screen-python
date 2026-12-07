"""Render background.png for the MinimalDark88 theme (480×1920).

Run from this directory:  python make_background.py
"""
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

W, H    = 480, 1920
BG      = (4, 6, 6)
BORDER  = (62, 112, 104)
DIVIDER = (28, 50, 47)
ACCENT  = (46, 212, 176)
ACCENT_DIM = (30, 140, 122)
SUBTLE  = (92, 110, 105)

FONTS     = Path(__file__).resolve().parents[2] / "fonts"
F_SECTION = ImageFont.truetype(str(FONTS / "jetbrains-mono" / "JetBrainsMono-ExtraBold.ttf"), 26)
F_LABEL   = ImageFont.truetype(str(FONTS / "jetbrains-mono" / "JetBrainsMono-Bold.ttf"), 14)
F_SUB     = ImageFont.truetype(str(FONTS / "jetbrains-mono" / "JetBrainsMono-Regular.ttf"), 13)

img = Image.new("RGB", (W, H), BG)
d   = ImageDraw.Draw(img)

RADIUS = 16
MARGIN = 8
PAD_X  = 20
HDR_H  = 36

# (y_top, y_bottom, section_label, sub_label)
cards = [
    (2,    78,   None,    None),
    (82,   640,  "CPU",   "Ryzen 9 9950X3D"),
    (644,  1000, "GPU",   "NVIDIA RTX 3060"),
    (1004, 1174, "MEM",   None),
    (1178, 1520, "NET",   None),
    (1524, 1918, "DISK",  None),
]

for (yt, yb, label, sub) in cards:
    d.rounded_rectangle([MARGIN, yt, W - MARGIN, yb], radius=RADIUS,
                        outline=BORDER, width=2)
    if label:
        line_y = yt + HDR_H
        d.line([(MARGIN + 1, line_y), (W - MARGIN - 1, line_y)], fill=DIVIDER, width=1)
        d.text((PAD_X, yt + 5), label, font=F_SECTION, fill=ACCENT)
        if sub:
            d.text((PAD_X + 80, yt + 11), sub, font=F_SUB, fill=SUBTLE)

# Accent strip on HEADER card (kept inside the radius=16 rounded left corners)
d.rectangle([(MARGIN + 1, 16), (MARGIN + 5, 64)], fill=ACCENT)

# ── CPU section labels ──────────────────────────────────────────────────────
d.text((PAD_X, 280), "CCD0", font=F_LABEL, fill=ACCENT)
d.text((PAD_X, 370), "CCD1", font=F_LABEL, fill=ACCENT_DIM)

# ── GPU graph label ─────────────────────────────────────────────────────────
d.text((PAD_X, 852), "GPU UTIL %", font=F_SUB, fill=SUBTLE)

# ── MEM section sub-label ───────────────────────────────────────────────────
d.text((164, 1059), "used", font=F_SUB, fill=SUBTLE)
d.text((106, 1085), "total", font=F_SUB, fill=SUBTLE)

# ── NET labels ──────────────────────────────────────────────────────────────
d.text((PAD_X, 1222), "ETH  ↓", font=F_SUB, fill=SUBTLE)
d.text((PAD_X, 1366), "ETH  ↑", font=F_SUB, fill=SUBTLE)

# ── DISK R/W labels ─────────────────────────────────────────────────────────
d.text((PAD_X, 1689), "READ  MB/s",  font=F_SUB, fill=SUBTLE)
d.text((PAD_X, 1799), "WRITE MB/s", font=F_SUB, fill=SUBTLE)

out = Path(__file__).with_name("background.png")
img.save(out)
print(f"wrote {out}  ({W}×{H})")
