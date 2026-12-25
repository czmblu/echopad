package io.github.czmblu.echopad;

import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;

/**
 * Mirrors a finished MP4 left-right without touching the video: the camera feeds the encoder directly and MediaMuxer only
 * knows rotations, but the file has a matrix that says how to show the picture, and players follow it.
 */
final class Mp4Mirror {
    static void apply(File f) throws IOException {
        try (RandomAccessFile r = new RandomAccessFile(f, "rw")) {
            if (!walk(r, 0, r.length())) throw new IOException("no video track");
        }
    }

    private static boolean walk(RandomAccessFile r, long at, long end) throws IOException {
        boolean done = false;
        while (at + 8 <= end) {
            r.seek(at);
            long size = r.readInt() & 0xffffffffL;
            int type = r.readInt(), head = 8;
            if (size == 1) { size = r.readLong(); head = 16; }
            if (size == 0) size = end - at;
            if (size < head || at + size > end) break;
            if (type == 0x6d6f6f76 || type == 0x7472616b) done |= walk(r, at + head, at + size);     // moov, trak
            else if (type == 0x746b6864) done |= header(r, at + head);                               // tkhd
            at += size;
        }
        return done;
    }

    /** Matrix {a,b,u, c,d,v, x,y,w}: a point goes to (a*px + c*py + x, b*px + d*py + y). The mirror changes the sign of the first. */
    private static boolean header(RandomAccessFile r, long at) throws IOException {
        r.seek(at);
        long m = at + (r.readByte() == 1 ? 52 : 40);
        r.seek(m);
        int[] v = new int[9];
        for (int i = 0; i < 9; i++) v[i] = r.readInt();
        int w = r.readInt(), h = r.readInt();
        if (w == 0 || h == 0) return false;                  // not a picture
        v[0] = -v[0]; v[3] = -v[3];
        v[6] = shift(v[0], v[3], w, h);                      // keeps the picture at 0,0
        v[7] = shift(v[1], v[4], w, h);
        r.seek(m);
        for (int x : v) r.writeInt(x);
        return true;
    }

    private static int shift(int a, int b, int w, int h) {
        long x = a * (long) w >> 16, y = b * (long) h >> 16;
        return (int) -(Math.min(0, x) + Math.min(0, y));
    }
}
