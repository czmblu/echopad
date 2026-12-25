package io.github.czmblu.echopad;

/** Rotazione di un'immagine NV21 (0, 90, 180, 270 gradi in senso orario). */
final class Nv21 {
    static byte[] rotate(byte[] s, int w, int h, int deg) {
        if (deg == 0) return s;
        byte[] d = new byte[s.length];
        int ow = deg == 180 ? w : h;
        for (int y = 0; y < h; y++)
            for (int x = 0; x < w; x++) {
                int nx = deg == 90 ? h - 1 - y : deg == 180 ? w - 1 - x : y;
                int ny = deg == 90 ? x : deg == 180 ? h - 1 - y : w - 1 - x;
                d[ny * ow + nx] = s[y * w + x];
            }
        int b = w * h, cw = w / 2, ch = h / 2, ocw = deg == 180 ? cw : ch;
        for (int y = 0; y < ch; y++)
            for (int x = 0; x < cw; x++) {
                int nx = deg == 90 ? ch - 1 - y : deg == 180 ? cw - 1 - x : y;
                int ny = deg == 90 ? x : deg == 180 ? ch - 1 - y : cw - 1 - x;
                int i = b + (y * cw + x) * 2, o = b + (ny * ocw + nx) * 2;
                d[o] = s[i]; d[o + 1] = s[i + 1];
            }
        return d;
    }

    /** Left-right, in a new array. */
    static byte[] mirror(byte[] s, int w, int h) {
        byte[] d = new byte[s.length];
        for (int y = 0; y < h; y++)
            for (int x = 0, r = y * w; x < w; x++) d[r + w - 1 - x] = s[r + x];
        for (int y = 0; y < h / 2; y++)
            for (int x = 0, r = w * h + y * w; x < w; x += 2) { d[r + w - 2 - x] = s[r + x]; d[r + w - 1 - x] = s[r + x + 1]; }
        return d;
    }
}
