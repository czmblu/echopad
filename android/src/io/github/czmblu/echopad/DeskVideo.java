package io.github.czmblu.echopad;

import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.view.Surface;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.ByteBuffer;

/**
 * The PC's second screen, drawn by the device's video chip straight on a surface under the page (13/12/2026). In the page
 * itself a video loses frames and time: WebView copies every frame, here nothing does.
 * Stream (deskvideo.py on the PC): packets of [4 bytes length][data]; first SPS+PPS with the picture size in front
 * ([2 bytes w][2 bytes h]), then one H.264 frame each; an empty packet means "nothing changed, still here".
 */
final class DeskVideo {
    interface Events { void first(); void ended(String why); }

    private final String url;
    private final Surface surface;
    private final Events events;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private volatile boolean stop;
    private volatile HttpURLConnection conn;
    private final Thread reader;
    // counters for stats(): frames received, decoded, shown, skipped; milliseconds inside the decoder
    private volatile int in, out, shown, skipped;
    private volatile long spent;
    private final long[] when = new long[256];

    DeskVideo(String url, Surface surface, Events events) {
        this.url = url;
        this.surface = surface;
        this.events = events;
        reader = new Thread(this::run, "desk-video");
        reader.start();
    }

    /** Returns only when the surface is no longer in use. */
    void stop() {
        stop = true;
        HttpURLConnection c = conn;
        if (c != null) new Thread(c::disconnect).start();
        reader.interrupt();
        try { reader.join(1500); } catch (InterruptedException ignored) { }
    }

    String stats() {
        return "{\"in\":" + in + ",\"out\":" + out + ",\"shown\":" + shown + ",\"skipped\":" + skipped + ",\"ms\":" + (out > 0 ? spent / out : 0) + "}";
    }

    private void run() {
        String why = "";
        MediaCodec codec = null;
        Thread drain = null;
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
            conn = c;
            c.setConnectTimeout(5000);
            c.setReadTimeout(8000);
            if (c.getResponseCode() != 200) throw new Exception("HTTP " + c.getResponseCode());
            DataInputStream is = new DataInputStream(new BufferedInputStream(c.getInputStream(), 1 << 16));
            byte[] buf = new byte[1 << 18];
            while (!stop) {
                int n = is.readInt();
                if (n == 0) continue;
                if (n < 0 || n > 8 << 20) throw new Exception("bad packet");
                if (buf.length < n) buf = new byte[n * 2];
                is.readFully(buf, 0, n);
                if (codec == null) {
                    int w = (buf[0] & 255) << 8 | buf[1] & 255, h = (buf[2] & 255) << 8 | buf[3] & 255;
                    codec = open(w, h, ByteBuffer.wrap(java.util.Arrays.copyOfRange(buf, 4, n)));
                    final MediaCodec mc = codec;
                    drain = new Thread(() -> drain(mc), "desk-draw");
                    drain.setPriority(Thread.MAX_PRIORITY);
                    drain.start();
                    continue;
                }
                int i = -1;
                while (!stop && (i = codec.dequeueInputBuffer(20000)) < 0) { }
                if (stop) break;
                ByteBuffer b = codec.getInputBuffer(i);
                b.clear();
                b.put(buf, 0, n);
                when[in & 255] = System.nanoTime();
                codec.queueInputBuffer(i, 0, n, in * 16667L, 0);
                in++;
            }
        } catch (Exception e) {
            why = String.valueOf(e.getMessage());
            if (!stop) android.util.Log.w("EchoPad", "desk video", e);
        }
        boolean mine = stop;
        stop = true;
        if (drain != null) try { drain.join(1000); } catch (InterruptedException ignored) { }
        if (codec != null) {
            try { codec.stop(); } catch (Exception ignored) { }
            codec.release();
        }
        HttpURLConnection c = conn;
        if (c != null) c.disconnect();
        final String w = why;
        if (!mine) ui.post(() -> events.ended(w));
    }

    private MediaCodec open(int w, int h, ByteBuffer csd) throws Exception {
        MediaFormat f = MediaFormat.createVideoFormat("video/avc", w, h);
        f.setByteBuffer("csd-0", csd);
        f.setInteger(MediaFormat.KEY_PRIORITY, 0);
        f.setInteger(MediaFormat.KEY_OPERATING_RATE, 120);
        MediaCodec c = MediaCodec.createDecoderByType("video/avc");
        try {
            if (Build.VERSION.SDK_INT >= 30 && c.getCodecInfo().getCapabilitiesForType("video/avc")
                    .isFeatureSupported(MediaCodecInfo.CodecCapabilities.FEATURE_LowLatency)) {
                f.setInteger(MediaFormat.KEY_LOW_LATENCY, 1);          // asking a chip that can't makes configure() fail
            }
            c.configure(f, surface, null, 0);
            c.setOnFrameRenderedListener((mc, us, ns) -> shown++, ui);
            c.start();
        } catch (Exception e) {
            c.release();
            throw e;
        }
        return c;
    }

    private void drain(MediaCodec c) {
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        boolean told = false, skip = false;
        try {
            while (!stop) {
                int i = c.dequeueOutputBuffer(info, 20000);
                if (i < 0) continue;
                long ms = (System.nanoTime() - when[(int) (info.presentationTimeUs / 16667L) & 255]) / 1000000L;
                spent += ms;
                // behind: skip to catch up, but never two in a row. (Counting the frames Android reports as shown doesn't
                // work: it drops some without saying so, and the picture ended up frozen for good.)
                skip = !skip && ms > 60;
                c.releaseOutputBuffer(i, !skip);
                if (skip) skipped++;
                out++;
                if (!told) { told = true; ui.post(events::first); }
            }
        } catch (IllegalStateException ignored) {              // codec gone: the reader reports it
        }
    }
}
