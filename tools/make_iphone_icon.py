"""EchoPad's iPhone Home Screen icon, in the style of the Security and Control ones (coloured background, white sign). Usage: python3 make_iphone_icon.py <out.png>"""
import math, sys
from PIL import Image, ImageDraw, ImageFilter
N = 1024
TOP, BOT = (56, 189, 248), (37, 99, 235)
img = Image.new("RGBA", (N, N))
d = ImageDraw.Draw(img)
for y in range(N):
    t = y / (N - 1)
    d.line([(0, y), (N, y)], fill=tuple(int(TOP[k] + (BOT[k] - TOP[k]) * t) for k in range(3)) + (255,))
c, r = N / 2, N * 0.29
d.ellipse([c - r, c - r, c + r, c + r], outline=(255, 255, 255, 90), width=int(N * 0.026))
w, steps = int(N * 0.062), 160
for i in range(steps):
    t = i / steps
    a0 = -250 + 200 * t
    ww = int(N * 0.026 + (w - N * 0.026) * t ** 0.7)
    d.arc([c - r, c - r, c + r, c + r], a0, a0 + 200 / steps + 0.4, fill=(255, 255, 255, int(255 * t ** 1.4)), width=ww)
a = math.radians(-50)
hx, hy = c + r * math.cos(a), c + r * math.sin(a)
glow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
ImageDraw.Draw(glow).ellipse([hx - w * 1.5, hy - w * 1.5, hx + w * 1.5, hy + w * 1.5], fill=(255, 255, 255, 170))
img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(N * 0.025)))
ImageDraw.Draw(img).ellipse([hx - w * .62, hy - w * .62, hx + w * .62, hy + w * .62], fill=(255, 255, 255, 255))
ImageDraw.Draw(img).ellipse([c - N * .045, c - N * .045, c + N * .045, c + N * .045], fill=(255, 255, 255, 235))
img.convert("RGB").resize((180, 180), Image.LANCZOS).save(sys.argv[1])
