"""Icona di EchoPad (24/11/2026): l'anello "Halo" con la scia, su fondo scuro. Uso: python3 genera_icona.py <cartella>"""
import math, sys
from PIL import Image, ImageDraw, ImageFilter
OUT = sys.argv[1] if len(sys.argv) > 1 else "."
N = 1024
BG, CYAN, LIGHT = (15, 17, 21), (79, 209, 255), (191, 234, 255)


def icon(full_bleed=True):
    img = Image.new("RGBA", (N, N), BG + (255,) if full_bleed else (0, 0, 0, 0))
    c, r = N / 2, N * 0.30
    # bagliore morbido dietro l'anello
    glow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse([c - r * 1.08, c - r * 1.08, c + r * 1.08, c + r * 1.08], outline=CYAN + (150,), width=int(N * 0.06))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(N * 0.035)))
    d = ImageDraw.Draw(img)
    # anello sottile
    d.ellipse([c - r, c - r, c + r, c + r], outline=CYAN + (110,), width=int(N * 0.018))
    # scia: un arco che parte trasparente e finisce pieno (come la cometa dell'Halo)
    w = int(N * 0.05)
    steps = 140
    for i in range(steps):
        t = i / steps
        a0 = -90 + 200 * t - 160
        col = tuple(int(CYAN[k] + (LIGHT[k] - CYAN[k]) * t ** 3) for k in range(3)) + (int(255 * t ** 1.6),)
        ww = int(N * 0.018 + (w - N * 0.018) * t ** 0.7)          # parte sottile come l'anello e si allarga
        d.arc([c - r, c - r, c + r, c + r], a0, a0 + 200 / steps + 0.3, fill=col, width=ww)
    # testa della scia, piu' luminosa
    a = math.radians(-90 + 200 - 160)
    hx, hy = c + r * math.cos(a), c + r * math.sin(a)
    head = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(head).ellipse([hx - w, hy - w, hx + w, hy + w], fill=LIGHT + (255,))
    img.alpha_composite(head.filter(ImageFilter.GaussianBlur(N * 0.012)))
    # punto centrale tenue
    dot = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(dot).ellipse([c - N * 0.05, c - N * 0.05, c + N * 0.05, c + N * 0.05], fill=CYAN + (90,))
    img.alpha_composite(dot.filter(ImageFilter.GaussianBlur(N * 0.03)))
    return img


full = icon(True)
for n in (180, 192, 512):
    full.convert("RGB").resize((n, n), Image.LANCZOS).save(f"{OUT}/echopad-{n}.png", optimize=True)
# Android: primo piano dell'icona adattiva (108 dp, il cerchio deve stare nei 66 dp centrali)
fg = Image.new("RGBA", (N, N), (0, 0, 0, 0))
small = icon(False).resize((int(N * 0.62), int(N * 0.62)), Image.LANCZOS)
fg.alpha_composite(small, ((N - small.width) // 2, (N - small.height) // 2))
for name, n in (("mdpi", 108), ("hdpi", 162), ("xhdpi", 216), ("xxhdpi", 324), ("xxxhdpi", 432)):
    fg.resize((n, n), Image.LANCZOS).save(f"{OUT}/fg-{name}.png", optimize=True)
for name, n in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
    full.convert("RGB").resize((n, n), Image.LANCZOS).save(f"{OUT}/legacy-{name}.png", optimize=True)
print("fatto")
