package io.github.czmblu.echopad;

import java.util.Arrays;

/** The flipped picture: every pixel and its colour end up where they must. */
public class FlipTest {
    public static void main(String[] a) {
        int w = 8, h = 4;
        byte[] s = new byte[w * h * 3 / 2];
        for (int i = 0; i < s.length; i++) s[i] = (byte) (i + 1);
        byte[] m = Nv21.mirror(s, w, h);
        for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) check(m[y * w + x] == s[y * w + w - 1 - x], "luma " + x + "," + y);
        for (int y = 0; y < h / 2; y++) for (int x = 0; x < w / 2; x++) for (int c = 0; c < 2; c++)
            check(m[w * h + y * w + x * 2 + c] == s[w * h + y * w + (w / 2 - 1 - x) * 2 + c], "colour " + x + "," + y);
        check(Arrays.equals(Nv21.mirror(m, w, h), s), "twice = as before");
        System.out.println("flip: ok");
        if (a.length > 0) try { Mp4Mirror.apply(new java.io.File(a[0])); } catch (java.io.IOException e) { throw new RuntimeException(e); }
    }

    private static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }
}
