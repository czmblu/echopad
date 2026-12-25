"""Icon of EchoPad Security: a white shield on violet. Usage: make_security_icon.py <folder>"""
import sys
from PIL import Image, ImageDraw

OUT = sys.argv[1] if len(sys.argv) > 1 else "."
N, TOP, BOTTOM = 1024, (150, 108, 255), (78, 44, 214)
c = N / 2
col = Image.new("RGB", (1, N))
for y in range(N):
    col.putpixel((0, y), tuple(round(a + (b - a) * y / (N - 1)) for a, b in zip(TOP, BOTTOM)))
img = col.resize((N, N)).convert("RGBA")


def shield(k):
    """Outline of the shield, k = scale."""
    def q(p0, p1, p2):
        return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
                 (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in [x / 30 for x in range(31)]]
    right = [(0, -1), (.8, -.69), (.8, -.06)] + q((.8, -.06), (.74, .68), (0, 1))
    pts = right + [(-x, y) for x, y in reversed(right)]
    return [(c + x * k, c + y * k) for x, y in pts]


big = Image.new("L", (N * 2, N * 2), 0)
m = ImageDraw.Draw(big)
m.polygon([(x * 2, y * 2) for x, y in shield(N * .33)], fill=255)
e = N * .105
m.ellipse([(c - e) * 2, (c - e) * 2, (c + e) * 2, (c + e) * 2], fill=0)          # the lens
e = N * .052
m.ellipse([(c - e) * 2, (c - e) * 2, (c + e) * 2, (c + e) * 2], fill=255)
img.paste(Image.new("RGBA", (N, N), (255, 255, 255, 255)), (0, 0), big.resize((N, N), Image.LANCZOS))
for n in (180, 1024):
    img.convert("RGB").resize((n, n), Image.LANCZOS).save(f"{OUT}/security-{n}.png", optimize=True)
