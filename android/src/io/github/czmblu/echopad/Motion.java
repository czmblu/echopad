package io.github.czmblu.echopad;

import java.nio.ByteBuffer;

/** Trova il movimento confrontando ogni fotogramma (ridotto a 80x60) con uno sfondo che si aggiorna piano.
 *  Java puro: si prova anche sul PC (prove/ProvaMotion.java). */
final class Motion {
    static final int GW = 80, GH = 60, N = GW * GH;
    private static final int WARM = 10;                 // fotogrammi per imparare lo sfondo (2 s)

    private final float[] bg = new float[N];
    private final int[] cells = new int[N];
    private final boolean[] hot = new boolean[N];
    private byte[] row = new byte[0];
    private int seen, run;

    int luma;            // luminosita' media 0-255
    float area;          // parte dell'immagine che si muove, 0-1
    boolean lightJump;   // la luce di tutta la stanza e' cambiata di colpo
    float[] box;         // dove si muove: sinistra, alto, destra, basso (0-1), null se niente. Immagine come esce dal sensore

    void reset() { seen = 0; run = 0; area = 0; box = null; }

    /** Quanta parte dell'immagine deve muoversi perche' conti. */
    static float need(int sens) { return new float[]{.03f, .018f, .010f, .006f, .0035f}[Math.max(1, Math.min(5, sens)) - 1]; }

    /** sens 1 (poco sensibile) - 5 (molto). true = c'e' movimento (da almeno due fotogrammi di fila). */
    boolean feed(ByteBuffer y, int w, int h, int stride, int sens) {
        shrink(y, w, h, stride);
        return step(cells, sens);
    }

    private void shrink(ByteBuffer y, int w, int h, int stride) {
        int cw = w / GW, ch = h / GH;
        if (row.length < w) row = new byte[w];
        java.util.Arrays.fill(cells, 0);
        int rows = 0;
        for (int j = 0; j < ch; j += 2) rows++;
        int cols = 0;
        for (int i = 0; i < cw; i += 2) cols++;
        for (int gy = 0; gy < GH; gy++)
            for (int j = 0; j < ch; j += 2) {
                y.position((gy * ch + j) * stride);
                y.get(row, 0, w);
                for (int gx = 0, b = gy * GW; gx < GW; gx++, b++)
                    for (int i = 0, x = gx * cw; i < cw; i += 2) cells[b] += row[x + i] & 255;
            }
        for (int i = 0; i < N; i++) cells[i] /= rows * cols;
    }

    boolean step(int[] c, int sens) {
        long sum = 0;
        for (int v : c) sum += v;
        luma = (int) (sum / N);
        lightJump = false;
        if (seen < WARM) {
            for (int i = 0; i < N; i++) bg[i] = seen == 0 ? c[i] : bg[i] + (c[i] - bg[i]) * .35f;
            seen++; run = 0; area = 0; box = null;
            return false;
        }
        // l'esposizione automatica schiarisce o scurisce tutto insieme: si toglie con il rapporto fra le mediane
        float gain = (median(c) + 4f) / (median(bg) + 4f);
        gain = Math.max(.6f, Math.min(1.7f, gain));
        float thr = 34 - 5 * sens;                      // sens 3 -> 19 livelli su 255
        if (luma < 40) thr = Math.max(8, thr * .7f);    // al buio i contrasti sono piu' piccoli
        int raw = 0;
        for (int i = 0; i < N; i++) {
            hot[i] = Math.abs(c[i] - bg[i] * gain) > thr;
            if (hot[i]) raw++;
        }
        if (raw > N * .6f) {                            // cambiato quasi tutto: e' la luce, non una persona
            lightJump = true;
            seen = 0; run = 0; area = 0; box = null;
            return false;
        }
        int x0 = GW, y0 = GH, x1 = -1, y1 = -1;
        int n = 0;                                      // si contano solo le celle con vicine accese (via il rumore)
        for (int gy = 1; gy < GH - 1; gy++)
            for (int gx = 1; gx < GW - 1; gx++) {
                int i = gy * GW + gx;
                if (!hot[i]) continue;
                int k = (hot[i - 1] ? 1 : 0) + (hot[i + 1] ? 1 : 0) + (hot[i - GW] ? 1 : 0) + (hot[i + GW] ? 1 : 0);
                if (k < 2) continue;
                n++;
                x0 = Math.min(x0, gx); x1 = Math.max(x1, gx); y0 = Math.min(y0, gy); y1 = Math.max(y1, gy);
            }
        area = n / (float) N;
        box = n == 0 ? null : new float[]{x0 / (float) GW, y0 / (float) GH, (x1 + 1) / (float) GW, (y1 + 1) / (float) GH};
        for (int i = 0; i < N; i++) bg[i] += (c[i] - bg[i]) * (hot[i] ? .012f : .06f);
        run = area >= need(sens) ? run + 1 : 0;
        return run >= 2;
    }

    private static int median(int[] v) {
        int[] h = new int[256];
        for (int x : v) h[Math.max(0, Math.min(255, x))]++;
        return mid(h);
    }

    private static int median(float[] v) {
        int[] h = new int[256];
        for (float x : v) h[Math.max(0, Math.min(255, Math.round(x)))]++;
        return mid(h);
    }

    private static int mid(int[] h) {
        int k = 0;
        for (int i = 0; i < 256; i++) if ((k += h[i]) >= N / 2) return i;
        return 255;
    }
}
