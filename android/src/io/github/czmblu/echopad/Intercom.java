package io.github.czmblu.echopad;

import android.content.Context;
import android.content.pm.PackageManager;
import android.media.*;
import android.media.audiofx.AcousticEchoCanceler;
import android.media.audiofx.NoiseSuppressor;
import android.util.Log;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Set;
import java.util.concurrent.*;

/**
 * Citofono della scheda Security (18/12/2026): dal telefono si ascolta il microfono del dispositivo e/o si parla
 * nel suo altoparlante, una cosa per volta o insieme. Tutto spento finche' qualcuno non lo accende dalla pagina,
 * e si spegne da solo quando la pagina si chiude.
 *
 * Collegamento: WebSocket /audio. Dalla pagina, testo "listen 1|0", "talk 1|0", "ping" e audio PCM 16 bit, 16 kHz,
 * mono (quando parla). Verso la pagina: testo "state <ascolto> <parla> <altri>" o "error <perche'>", e audio
 * dello stesso formato (quando ascolta).
 */
final class Intercom {
    interface Lights { void audio(boolean mic, boolean speaker); }

    static final int RATE = 16000, FRAME = 640;                  // 20 ms
    private static final String TAG = "echopad-intercom";
    private final Context ctx;
    private final Lights lights;
    private final Set<Peer> listeners = ConcurrentHashMap.newKeySet();
    private final Object talkLock = new Object();
    private volatile Peer talker;
    private Thread mic, speaker;
    private volatile AudioTrack track;
    private final BlockingQueue<byte[]> toPlay = new LinkedBlockingQueue<>();
    private final java.util.concurrent.atomic.AtomicInteger queued = new java.util.concurrent.atomic.AtomicInteger();   // byte in coda per l'altoparlante
    private int volBefore = -1, volSet = -1;

    Intercom(Context ctx, Lights lights) { this.ctx = ctx; this.lights = lights; }

    int listening() { return listeners.size(); }
    boolean talking() { return talker != null; }
    boolean micAllowed() { return ctx.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED; }

    private final class Peer {
        final Ws ws;
        final BlockingQueue<byte[]> out = new ArrayBlockingQueue<>(25);   // 0,5 s: se la rete non sta dietro si salta
        boolean listen, talk;
        Thread sender;
        Peer(Ws ws) { this.ws = ws; }
    }

    /** Gira sul thread del collegamento finche' la pagina resta collegata. */
    void session(Ws ws) {
        Peer p = new Peer(ws);
        try {
            state(p);
            byte[] m;
            while ((m = ws.read()) != null) {
                if (ws.opcode == Ws.BINARY) { if (p.talk) play(m); continue; }
                String t = new String(m, StandardCharsets.UTF_8).trim();
                switch (t) {
                    case "listen 1": listen(p, true); break;
                    case "listen 0": listen(p, false); break;
                    case "talk 1": talk(p, true); break;
                    case "talk 0": talk(p, false); break;
                    case "ping": ws.text("pong"); break;
                }
            }
        } catch (IOException ignored) {
        } finally {
            listen(p, false);
            talk(p, false);
        }
    }

    private void state(Peer p) {
        try { p.ws.text("state " + (p.listen ? 1 : 0) + " " + (p.talk ? 1 : 0) + " " + (talker != null && talker != p ? 1 : 0)); }
        catch (IOException ignored) {}
    }

    private void error(Peer p, String why) { try { p.ws.text("error " + why); } catch (IOException ignored) {} }

    // ---------------------------------------------------------------- ascoltare (microfono -> telefono)

    private synchronized void listen(Peer p, boolean on) {
        if (on == p.listen) { state(p); return; }
        if (on && !micAllowed()) { error(p, "nomic"); state(p); return; }
        p.listen = on;
        if (on) {
            listeners.add(p);
            p.sender = new Thread(() -> {
                try { while (p.listen) { byte[] b = p.out.poll(1, TimeUnit.SECONDS); if (b != null) p.ws.send(Ws.BINARY, b); } }
                catch (IOException | InterruptedException ignored) {}
            }, "intercom-send");
            p.sender.start();
            if (mic == null || !mic.isAlive()) { mic = new Thread(this::record, "intercom-mic"); mic.start(); }
        } else {
            listeners.remove(p);
            if (p.sender != null) p.sender.interrupt();
        }
        lights.audio(!listeners.isEmpty(), talker != null);
        state(p);
    }

    private void record() {
        AudioRecord rec = null;
        try {
            int min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            rec = new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, RATE, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(min, FRAME * 8));
            if (rec.getState() != AudioRecord.STATE_INITIALIZED) throw new IllegalStateException("microphone not ready");
            // l'eco di quello che esce dall'altoparlante (chi parla dal telefono non deve sentirsi)
            if (AcousticEchoCanceler.isAvailable()) { AcousticEchoCanceler a = AcousticEchoCanceler.create(rec.getAudioSessionId()); if (a != null) a.setEnabled(true); }
            if (NoiseSuppressor.isAvailable()) { NoiseSuppressor n = NoiseSuppressor.create(rec.getAudioSessionId()); if (n != null) n.setEnabled(true); }
            rec.startRecording();
            byte[] b = new byte[FRAME];
            Agc agc = new Agc();
            while (!listeners.isEmpty()) {
                int n = 0;
                while (n < FRAME) { int r = rec.read(b, n, FRAME - n); if (r <= 0) throw new IllegalStateException("read " + r); n += r; }
                agc.apply(b);
                for (Peer p : listeners) if (!p.out.offer(b.clone())) { p.out.poll(); p.out.offer(b.clone()); }
            }
        } catch (Exception e) {
            Log.w(TAG, "microphone", e);
            for (Peer p : listeners) { error(p, "mic"); listen(p, false); }
        } finally {
            if (rec != null) { try { rec.stop(); } catch (Exception ignored) {} rec.release(); }
        }
    }

    // ---------------------------------------------------------------- parlare (telefono -> altoparlante)

    private void talk(Peer p, boolean on) {
        synchronized (talkLock) {
            if (on && talker != null && talker != p) { error(p, "busy"); state(p); return; }
            if (on == p.talk) { state(p); return; }
            p.talk = on;
            if (on) {
                talker = p;
                openTrack();
            } else if (talker == p) {
                talker = null;
                closeTrack();
            }
        }
        lights.audio(!listeners.isEmpty(), talker != null);
        state(p);
    }

    /**
     * L'altoparlante. Su questi Android una traccia comincia a suonare solo quando il suo buffer e' pieno: per questo
     * il buffer e' piccolo (~0,1 s) e un thread lo riempie di continuo con scritture bloccanti, prima il campanello e
     * poi la voce; il ritardo lo limita la coda (al massimo ~0,4 s, il di piu' si salta).
     * (18/12: con un buffer da 0,5 s e scritture non bloccanti la traccia restava ferma e muta.)
     */
    private void openTrack() {
        int min = AudioTrack.getMinBufferSize(RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
        AudioTrack t = new AudioTrack.Builder()
                .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                .setAudioFormat(new AudioFormat.Builder().setSampleRate(RATE).setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                .setBufferSizeInBytes(Math.max(min, RATE / 5))           // ~0,1 s
                .setTransferMode(AudioTrack.MODE_STREAM).build();
        // volume: se e' molto basso lo si alza per il tempo della chiamata, poi torna com'era
        AudioManager am = ctx.getSystemService(AudioManager.class);
        int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC), now = am.getStreamVolume(AudioManager.STREAM_MUSIC);
        if (now < max * 6 / 10) { volBefore = now; volSet = max * 6 / 10; am.setStreamVolume(AudioManager.STREAM_MUSIC, volSet, 0); }
        toPlay.clear(); queued.set(0);
        track = t;
        t.play();
        byte[] ding = chime();                                          // chi e' in casa sa che qualcuno sta per parlare
        queued.addAndGet(ding.length); toPlay.offer(ding);
        speaker = new Thread(() -> {
            byte[] silence = new byte[FRAME];
            try {
                while (track == t) {
                    byte[] b = toPlay.poll(40, TimeUnit.MILLISECONDS);
                    if (b != null) queued.addAndGet(-b.length);
                    else b = silence;                                   // niente voce: silenzio, cosi' la traccia resta viva
                    if (t.write(b, 0, b.length) < 0) break;
                }
            } catch (InterruptedException ignored) {}
        }, "intercom-speaker");
        speaker.start();
    }

    private void closeTrack() {
        AudioTrack t = track;
        track = null;
        if (speaker != null) { speaker.interrupt(); try { speaker.join(500); } catch (InterruptedException ignored) {} speaker = null; }
        if (t != null) { try { t.stop(); } catch (Exception ignored) {} t.release(); }
        toPlay.clear(); queued.set(0);
        if (volBefore >= 0) {
            AudioManager am = ctx.getSystemService(AudioManager.class);
            if (am.getStreamVolume(AudioManager.STREAM_MUSIC) == volSet) am.setStreamVolume(AudioManager.STREAM_MUSIC, volBefore, 0);
            volBefore = volSet = -1;
        }
    }

    private void play(byte[] pcm) {
        if (track == null || pcm.length < 2) return;
        if (queued.get() > RATE * 2 * 4 / 10) return;                      // piu' di 0,4 s indietro: si salta, il ritardo non cresce
        byte[] b = (pcm.length & 1) == 0 ? pcm : java.util.Arrays.copyOf(pcm, pcm.length - 1);
        queued.addAndGet(b.length);
        toPlay.offer(b);
    }

    /**
     * Volume automatico di quello che si ascolta: i microfoni dell'Echo Show danno un segnale bassissimo (stanza
     * silenziosa intorno a -60 dB, una voce a qualche metro -40 dB). Porta la voce verso -20 dB, al massimo x24
     * (+27 dB); sale piano e scende subito, cosi' un rumore forte non esplode. Limitatore morbido in uscita.
     */
    static final class Agc {
        static final double TARGET = 3000, MAX = 24;
        double level = 300, gain = 4;

        void apply(byte[] b) {
            int n = b.length / 2;
            double sum = 0;
            for (int i = 0; i < n; i++) { double v = (short) ((b[2 * i] & 0xff) | (b[2 * i + 1] << 8)); sum += v * v; }
            double rms = Math.sqrt(sum / Math.max(1, n));
            level = rms > level ? level + (rms - level) * 0.5 : level + (rms - level) * 0.02;   // segue in fretta i suoni forti
            double want = Math.max(1, Math.min(MAX, TARGET / Math.max(1, level)));
            gain += (want - gain) * (want < gain ? 0.5 : 0.03);
            for (int i = 0; i < n; i++) {
                double v = (short) ((b[2 * i] & 0xff) | (b[2 * i + 1] << 8)) * gain / 32768.0;
                v = v > 0.6 ? 0.6 + 0.4 * Math.tanh((v - 0.6) / 0.4) : v < -0.6 ? -0.6 - 0.4 * Math.tanh((-v - 0.6) / 0.4) : v;
                short o = (short) Math.round(v * 32767);
                b[2 * i] = (byte) o; b[2 * i + 1] = (byte) (o >> 8);
            }
        }
    }

    /** Due note brevi (re-la), come un campanello, 16 bit mono. */
    static byte[] chime() {
        double[][] notes = {{587.33, 0.13}, {880.0, 0.22}};
        int total = 0;
        for (double[] n : notes) total += (int) (RATE * n[1]);
        byte[] b = new byte[total * 2 + RATE / 10 * 2];
        int i = 0;
        for (double[] n : notes) {
            int len = (int) (RATE * n[1]);
            for (int k = 0; k < len; k++, i++) {
                double env = Math.min(1, k / (RATE * 0.005)) * Math.exp(-3.0 * k / len);
                short v = (short) (Math.sin(2 * Math.PI * n[0] * k / RATE) * env * 9000);
                b[2 * i] = (byte) v; b[2 * i + 1] = (byte) (v >> 8);
            }
        }
        return b;
    }
}
