package io.github.czmblu.echopad;

import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.media.MediaMuxer;
import android.os.Bundle;
import android.os.Handler;
import android.util.Log;
import android.view.Surface;
import java.io.File;
import java.nio.ByteBuffer;
import java.util.ArrayDeque;

/** Codifica H.264 in hardware. Tiene in memoria gli ultimi secondi (se richiesti) e scrive le clip in MP4.
 *  Tutto gira sul thread della telecamera. */
final class Recorder {
    /** Riceve il video mentre viene codificato (il PC che usa la telecamera come webcam). Sul thread della telecamera. */
    interface Tap { void frame(byte[] data, boolean key); }

    private static final class Frame { byte[] data; long us; boolean key; }

    final Surface surface;
    private final MediaCodec codec;
    private final ArrayDeque<Frame> ring = new ArrayDeque<>();
    private MediaFormat format;
    private MediaMuxer mux;
    private int track, rotation;
    private boolean mirror;
    private File part, pending;
    private long t0, last = -1;
    private boolean dead;
    long prerollUs;
    final java.util.List<Tap> taps;

    Recorder(int w, int h, int fps, int bitrate, Handler handler, java.util.List<Tap> taps, Runnable onFail) throws Exception {
        this.taps = taps;
        MediaFormat f = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, w, h);
        f.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
        f.setInteger(MediaFormat.KEY_BIT_RATE, bitrate);
        f.setInteger(MediaFormat.KEY_FRAME_RATE, fps);
        f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1);
        codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC);
        Surface s = null;
        try {
            codec.setCallback(new MediaCodec.Callback() {
                @Override public void onInputBufferAvailable(MediaCodec c, int i) {}
                @Override public void onOutputFormatChanged(MediaCodec c, MediaFormat nf) { format = nf; }
                @Override public void onError(MediaCodec c, MediaCodec.CodecException e) {
                    if (dead) return;               // dopo il primo errore ne arrivano a centinaia
                    dead = true;
                    Log.e(SecurityService.TAG, "encoder " + w + "x" + h, e);
                    handler.post(onFail);
                }
                @Override public void onOutputBufferAvailable(MediaCodec c, int i, MediaCodec.BufferInfo b) {
                    if (dead) return;
                    try {
                        if (b.size > 0 && (b.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                            ByteBuffer o = c.getOutputBuffer(i);
                            o.position(b.offset); o.limit(b.offset + b.size);
                            Frame fr = new Frame();
                            fr.data = new byte[b.size]; o.get(fr.data);
                            fr.us = b.presentationTimeUs;
                            fr.key = (b.flags & MediaCodec.BUFFER_FLAG_KEY_FRAME) != 0;
                            take(fr);
                        }
                        c.releaseOutputBuffer(i, false);
                    } catch (IllegalStateException e) { Log.w(SecurityService.TAG, "encoder chiuso", e); }
                }
            }, handler);
            codec.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            s = codec.createInputSurface();
            codec.start();
        } catch (Exception e) {
            if (s != null) s.release();
            codec.release();
            throw e;
        }
        surface = s;
    }

    /** SPS e PPS, da mettere davanti a ogni fotogramma chiave: chi si collega a meta' capisce il video. */
    private byte[] head() {
        if (format == null) return new byte[0];
        ByteBuffer a = format.getByteBuffer("csd-0"), b = format.getByteBuffer("csd-1");
        byte[] h = new byte[(a == null ? 0 : a.limit()) + (b == null ? 0 : b.limit())];
        int k = 0;
        for (ByteBuffer x : new ByteBuffer[]{a, b}) if (x != null) { ByteBuffer d = x.duplicate(); d.position(0); int n = d.remaining(); d.get(h, k, n); k += n; }
        return h;
    }

    /** Qualita' del video (bit al secondo): piu' alta quando lo guarda il PC. */
    void bitrate(int bps) {
        Bundle b = new Bundle();
        b.putInt(MediaCodec.PARAMETER_KEY_VIDEO_BITRATE, bps);
        b.putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0);
        try { codec.setParameters(b); } catch (IllegalStateException ignored) {}
    }

    private void take(Frame f) {
        if (!taps.isEmpty()) {
            byte[] d = f.data;
            if (f.key) { byte[] h = head(); d = new byte[h.length + f.data.length]; System.arraycopy(h, 0, d, 0, h.length); System.arraycopy(f.data, 0, d, h.length, f.data.length); }
            for (Tap t : taps) t.frame(d, f.key);
        }
        if (mux == null && pending != null && format != null && f.key && ring.isEmpty()) open();
        if (mux != null) { write(f); return; }
        if (prerollUs <= 0) return;
        if (ring.isEmpty() && !f.key) return;
        ring.add(f);
        // si butta un gruppo intero alla volta: la memoria deve sempre cominciare da un fotogramma chiave
        while (true) {
            Frame next = null; int k = 0;
            for (Frame x : ring) if (k++ > 0 && x.key) { next = x; break; }
            if (next == null || next.us > f.us - prerollUs) break;
            while (ring.peek() != next) ring.poll();
        }
    }

    private void open() {
        File p = pending; pending = null;
        try {
            mux = new MediaMuxer(p.getPath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            mux.setOrientationHint(rotation);
            track = mux.addTrack(format);
            mux.start();
            part = p; t0 = -1; last = -1;
        } catch (Exception e) {
            Log.e(SecurityService.TAG, "clip non aperta", e);
            if (mux != null) try { mux.release(); } catch (Exception ignored) {}
            mux = null; p.delete();
        }
    }

    private void write(Frame f) {
        if (t0 < 0) t0 = f.us;
        long us = Math.max(f.us - t0, last + 1);
        MediaCodec.BufferInfo b = new MediaCodec.BufferInfo();
        b.set(0, f.data.length, us, f.key ? MediaCodec.BUFFER_FLAG_KEY_FRAME : 0);
        try { mux.writeSampleData(track, ByteBuffer.wrap(f.data), b); last = us; }
        catch (Exception e) { Log.e(SecurityService.TAG, "scrittura clip", e); }
    }

    /** Comincia una clip in `file`. Se in memoria ci sono gia' i secondi di prima, partono da li'. */
    void start(File file, int rotation, boolean mirror) {
        this.rotation = rotation; this.mirror = mirror;
        pending = file;
        if (format != null && !ring.isEmpty()) {
            open();
            if (mux != null) for (Frame f : ring) write(f);
        }
        ring.clear();
        if (mux == null) {
            Bundle b = new Bundle();
            b.putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0);
            try { codec.setParameters(b); } catch (IllegalStateException ignored) {}
        }
    }

    /** Chiude la clip. Restituisce la durata in secondi, -1 se non c'e' niente di buono. */
    int stop() {
        pending = null;
        ring.clear();
        if (mux == null) return -1;
        boolean ok = last > 0;
        try { mux.stop(); } catch (Exception e) { ok = false; }
        try { mux.release(); } catch (Exception ignored) {}
        mux = null;
        if (!ok) { part.delete(); return -1; }
        if (mirror) try { Mp4Mirror.apply(part); } catch (Exception e) { Log.w(SecurityService.TAG, "clip non specchiata", e); }
        return (int) Math.max(1, Math.round(last / 1e6));
    }

    void release() {
        stop();
        dead = true;
        try { codec.stop(); } catch (Exception ignored) {}
        codec.release();
        surface.release();
    }
}
