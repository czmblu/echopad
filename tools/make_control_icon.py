"""Icon of EchoPad Control: three white sliders on orange (EchoPad is a ring on black, Security a shield on violet, so they
can't be mixed up on a phone). Usage: make_control_icon.py <web folder> [<android res folder>]"""
import sys
from PIL import Image, ImageDraw

N, TOP, BOTTOM = 1024, (255, 172, 64), (244, 92, 44)


def ground():
    img = Image.new("RGB", (1, N))
    for y in range(N):
        t = y / (N - 1)
        img.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)))
    return img.resize((N, N)).convert("RGBA")


def draw(bg=True, zoom=1.0):
    img = ground() if bg else Image.new("RGBA", (N, N), (0, 0, 0, 0))
    big = Image.new("RGBA", (N * 2, N * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    c, half, w = N, N * .60 * zoom, N * .085 * zoom
    for k, at in ((-1, .34), (0, -.42), (1, .10)):             # three sliders, each with its knob
        y, x, e = c + k * N * .40 * zoom, c + at * half, N * .135 * zoom
        d.rounded_rectangle([c - half, y - w / 2, c + half, y + w / 2], w / 2, fill=(255, 255, 255, 150))
        d.ellipse([x - e, y - e, x + e, y + e], fill=(255, 255, 255, 255))
    img.alpha_composite(big.resize((N, N), Image.LANCZOS))
    return img


full = draw()
for n in (180, 192, 512):
    full.convert("RGB").resize((n, n), Image.LANCZOS).save(f"{sys.argv[1]}/control-{n}.png", optimize=True)
if len(sys.argv) > 2:
    fg = draw(bg=False, zoom=.72)                             # adaptive icon: the outer third can be cut away
    for name, k in (("mdpi", 1), ("hdpi", 1.5), ("xhdpi", 2), ("xxhdpi", 3), ("xxxhdpi", 4)):
        full.convert("RGB").resize((int(48 * k),) * 2, Image.LANCZOS).save(f"{sys.argv[2]}/mipmap-{name}/ic_control.png", optimize=True)
        fg.resize((int(108 * k),) * 2, Image.LANCZOS).save(f"{sys.argv[2]}/mipmap-{name}/ic_control_fg.png", optimize=True)
