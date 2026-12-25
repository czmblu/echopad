package io.github.czmblu.echopad;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.hardware.camera2.*;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.*;
import android.os.*;
import android.os.Process;
import android.provider.Settings;
import android.util.Log;
import android.util.Range;
import android.util.Size;
import android.view.*;
import java.io.*;
import java.net.*;
import java.nio.ByteBuffer;
import java.security.SecureRandom;
import java.text.SimpleDateFormat;
import java.util.*;

/**
 * The Security tab (12/12/2026, prima app a parte "Echo Camera"): telecamera, movimento, clip, avvisi e blocco di EchoPad.
 * Sta nell'app e non sul PC, cosi' funziona anche a PC spento. Tiene aperta la telecamera solo quando serve (allarme inserito,
 * registrazione a mano, qualcuno che guarda). Dal telefono si comanda con la pagina web sulla porta 8780.
 * Parte solo dopo che si e' scelta una password: chi non usa la scheda non ha niente acceso.
 */
public class SecurityService extends Service implements Web.Host {
    static final String TAG = "EchoPadSec";
    static final int PORT = 8780, PORT_TLS = 8781;          // 8781: pagina sicura (https), serve per parlare dall'iPhone
    private static final int AW = 640, AH = 480, FPS = 15;
    private static final long TAIL = 10_000, MAX_CLIP = 120_000, MAX_MANUAL = 600_000, VIEW = 8_000, MIN_FREE = 500L << 20;
    private static final int HOT = 90, COOL = 82;      // gradi: sopra si ferma, sotto riparte
    // l'encoder di questo Echo rifiuta piu' di 1280x720 punti: 1024x768 ci sta e tiene tutta l'inquadratura (4:3)
    private static final int[][] SIZES = {{1024, 768}, {960, 720}, {640, 480}};

    static volatile SecurityService self;

    private SharedPreferences prefs;
    private HandlerThread thread;
    private Handler cam, ui;
    private Web web, webTls;
    private Tls tls;
    private String tlsFor = "";                         // indirizzi del certificato della pagina sicura
    private Intercom intercom;
    private View micDot, spkDot;
    private PowerManager.WakeLock wake;
    private WindowManager wm;
    private View dot;

    private CameraDevice device;
    private CameraCaptureSession session;
    private ImageReader reader;
    private Recorder rec;
    private boolean opening, sending, tooHot;
    private int sizeIndex, base;                       // base = come sta la telecamera; sopra ci vanno capovolgi e specchia
    private Range<Integer> fps, fast;                  // fast = per il PC che la usa come webcam
    private boolean fastOn;
    private final List<Recorder.Tap> taps = new java.util.concurrent.CopyOnWriteArrayList<>();
    private volatile long movedAt;                     // ultimo movimento visto, anche ad allarme spento
    private long fpsAt, fpsN; private volatile int seenFps;
    private long retryAt, armedAt, frames;
    private final Motion motion = new Motion();
    private long lastLook, lastMove, clipAt;
    private String clipName;
    private boolean wantThumb;
    private int stored;                                 // clip registrate da quando e' acceso
    private volatile long viewed;                       // ultima richiesta della diretta
    private volatile String problem = "";
    private volatile int temp = -1;

    private Alerts alerts;
    private long faultAt;                               // da quando la telecamera e' ferma con l'allarme inserito
    private boolean faultTold;

    private final Object frameLock = new Object();
    private byte[] live; private long liveId, liveAt;
    private byte[] liveJpeg; private long liveJpegId = -1;

    private long cpu0, cpuT0; private volatile int cpuPct; private int minute;

    private final Lock lock = new Lock();
    private LockScreen screen;
    private long frontAt;

    static SharedPreferences prefs(Context c) { return c.getSharedPreferences("security", MODE_PRIVATE); }

    /** Chosen a password at least once (or on the way to choosing it). */
    static boolean enabled(Context c) { return Build.VERSION.SDK_INT >= 28 && prefs(c).getBoolean("on", false); }

    static void start(Context c) {
        // Android 14+: without the permission a camera service can't start, and trying closes the app
        if (Build.VERSION.SDK_INT >= 34 && c.checkSelfPermission(android.Manifest.permission.CAMERA)
                != android.content.pm.PackageManager.PERMISSION_GRANTED) return;
        try { c.startForegroundService(new Intent(c, SecurityService.class)); }
        catch (IllegalStateException e) { Log.w(TAG, "start refused", e); }
    }

    private String t(String en, String it) { return prefs.getString("lang", "en").equals("it") ? it : en; }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public void onCreate() {
        super.onCreate();
        self = this;
        HubHost.start(this);
        prefs = prefs(this);
        secrets(prefs);
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("cam", "Security", NotificationManager.IMPORTANCE_LOW));
        fg();
        tls = new Tls(new File(getFilesDir(), "tls"));
        intercom = new Intercom(this, this::showAudio);
        clipDir().mkdirs();
        File[] broken = clipDir().listFiles((d, n) -> n.endsWith(".part"));
        if (broken != null) for (File f : broken) f.delete();   // clip rimaste a meta' per un riavvio
        ui = new Handler(Looper.getMainLooper());
        ui.post(this::guard);
        wm = getSystemService(WindowManager.class);
        wake = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "echopad:security");
        wake.setReferenceCounted(false);
        thread = new HandlerThread("cam");
        thread.start();
        cam = new Handler(thread.getLooper());
        sizeIndex = prefs.getInt("size", 0);
        armedAt = SystemClock.elapsedRealtime();
        alerts = new Alerts("https://ntfy.sh/", prefs.getString("topic", ""));
        if (armed()) alert(t("EchoPad restarted", "EchoPad è ripartito"), t("The alarm is still on.", "L'allarme è ancora inserito."), "arrows_counterclockwise");
        cam.post(this::tick);
    }

    /** Codice per entrare e valore del cookie: casuali, creati la prima volta. */
    static void secrets(SharedPreferences p) {
        SecureRandom r = new SecureRandom();
        String abc = "abcdefghjkmnpqrstuvwxyz23456789";
        if (!p.contains("topic")) {                    // canale di ntfy: chi sa il nome legge gli avvisi, quindi e' lungo e a caso
            StringBuilder t = new StringBuilder("ec");
            for (int i = 0; i < 20; i++) { if (i % 5 == 0) t.append('-'); t.append(abc.charAt(r.nextInt(abc.length()))); }
            p.edit().putString("topic", t.toString()).apply();
        }
        if (!p.contains("view")) {                     // chiave del PC collegato: solo guardare
            byte[] v = new byte[20]; r.nextBytes(v);
            StringBuilder s = new StringBuilder();
            for (byte x : v) s.append(String.format("%02x", x));
            p.edit().putString("view", s.toString()).apply();
        }
        if (p.contains("code") && p.contains("session")) return;
        StringBuilder c = new StringBuilder(), s = new StringBuilder();
        for (int i = 0; i < 10; i++) { if (i == 5) c.append('-'); c.append(abc.charAt(r.nextInt(abc.length()))); }
        byte[] b = new byte[24]; r.nextBytes(b);
        for (byte x : b) s.append(String.format("%02x", x));
        p.edit().putString("code", c.toString()).putString("session", s.toString()).apply();
    }

    private Notification note() {
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "cam").setSmallIcon(R.drawable.ic_security).setContentTitle("EchoPad Security")
                .setContentText(armed() ? "Alarm on" : "Alarm off").setContentIntent(open).setOngoing(true).build();
    }

    /** In primo piano: telecamera e, se c'e' il permesso, microfono (il citofono). */
    private void fg() {
        if (Build.VERSION.SDK_INT >= 30) {
            int type = android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA;
            if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED)
                type |= android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
            startForeground(1, note(), type);
        } else startForeground(1, note());
    }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        fg();
        cam.post(() -> retryAt = 0);
        return START_STICKY;
    }

    @Override public void onDestroy() {
        self = null;
        ui.removeCallbacksAndMessages(null);
        ui.post(() -> { if (screen != null) screen.hide(); });
        if (web != null) web.close();
        if (webTls != null) webTls.close();
        alerts.close();
        cam.post(() -> { cam.removeCallbacksAndMessages(null); closeCam(); thread.quitSafely(); });
        showDot(false);
        showAudio(false, false);
        super.onDestroy();
    }

    boolean armed() { return prefs.getBoolean("armed", false); }
    boolean locked() { return prefs.getBoolean("locked", false) && hasPassword(); }
    private boolean manual() { return prefs.getBoolean("manual", false); }
    boolean hasPassword() { return prefs.contains("password"); }
    private static long now() { return SystemClock.elapsedRealtime(); }
    private boolean grace() { return now() - armedAt < prefs.getInt("exit", 30) * 1000L; }

    // ---------------------------------------------------------------- un giro al secondo

    private void tick() {
        try {
            if (web == null) try { web = new Web(this, null, PORT); } catch (IOException e) { problem = t("Port " + PORT + " is taken.", "Porta " + PORT + " occupata."); }
            if (minute % 10 == 0) secure();
            temp = readTemp();
            if (temp >= HOT) tooHot = true; else if (temp < COOL) tooHot = false;
            boolean want = (armed() || manual() || now() - viewed < VIEW || !taps.isEmpty()) && !tooHot;
            if (want && device == null && !opening && now() > retryAt) openCam();
            if (!want && (device != null || opening)) closeCam();
            if (clipName != null) {
                boolean still = manual() || (armed() && now() - lastMove < TAIL);
                if (!still || now() - clipAt > (manual() ? MAX_MANUAL : MAX_CLIP)) endClip();
            }
            if (manual() && clipName == null && session != null) beginClip();
            if (session != null) targets();
            long n = frames, at = now();
            if (fpsAt > 0) seenFps = device == null ? 0 : (int) Math.round((n - fpsN) * 1000.0 / Math.max(1, at - fpsAt));
            fpsN = n; fpsAt = at;
            showDot(device != null);
            if (tooHot) problem = t("Too hot (" + temp + " °C): camera paused.", "Troppo caldo (" + temp + " °C): telecamera in pausa.");
            fault();
            long c = Process.getElapsedCpuTime(), t = now();
            if (t - cpuT0 >= 5000) { if (cpuT0 > 0) cpuPct = (int) ((c - cpu0) * 100 / (t - cpuT0)); cpu0 = c; cpuT0 = t; }
            if (++minute % 60 == 0) { log(); clean(); }
        } catch (Exception e) { Log.e(TAG, "tick", e); }
        cam.postDelayed(this::tick, 1000);
    }

    // ---------------------------------------------------------------- avvisi sul telefono

    private void alert(String title, String text, String tag) {
        if (prefs.getInt("alerts", 0) == 1) alerts.send(title, text, tag, link());
    }

    /** Indirizzo da aprire toccando l'avviso: quello di Tailscale (100.64-127.x.x), che va anche da fuori, se c'e'. */
    private static String link() {
        List<String> l = addresses();
        for (String s : l) if (s.matches("http://100\\.(6[4-9]|[7-9]\\d|1[01]\\d|12[0-7])\\..*")) return s;
        return l.isEmpty() ? null : l.get(0);
    }

    private static String clock() { return new SimpleDateFormat("HH:mm", Locale.ROOT).format(new Date()); }

    /** Allarme inserito ma telecamera ferma da un minuto: da fuori casa va saputo. Un avviso solo, finche' non riparte. */
    private void fault() {
        if (!armed() || session != null) {
            if (faultTold && armed()) alert(t("Camera back", "Telecamera ripartita"), t("Watching again since " + clock() + ".", "Alle " + clock() + " ha ripreso a sorvegliare."), "white_check_mark");
            faultAt = 0; faultTold = false;
            return;
        }
        if (faultAt == 0) faultAt = now();
        if (faultTold || now() - faultAt < 60_000) return;
        faultTold = true;
        alert(t("Camera stopped", "Telecamera ferma"), (problem.isEmpty() ? t("It doesn't start.", "Non si accende.") : problem)
                + t(" The alarm is on but it can't see.", " L'allarme è inserito ma non vede."), "warning");
    }

    /** La temperatura piu' alta fra i sensori del processore. */
    private int readTemp() {
        int best = -1, any = -1;
        File[] z = new File("/sys/class/thermal").listFiles((d, n) -> n.startsWith("thermal_zone"));
        if (z == null) return -1;
        for (File f : z) {
            String v = read(new File(f, "temp")), type = read(new File(f, "type"));
            if (v == null) continue;
            try {
                int t = Integer.parseInt(v); if (t > 1000) t /= 1000;
                if (t < 5 || t > 125) continue;
                any = Math.max(any, t);
                if (type != null && type.toLowerCase(Locale.ROOT).contains("cpu")) best = Math.max(best, t);
            } catch (NumberFormatException ignored) {}
        }
        return best > 0 ? best : any;
    }

    private static String read(File f) {
        try (BufferedReader r = new BufferedReader(new FileReader(f))) { String s = r.readLine(); return s == null ? null : s.trim(); }
        catch (IOException e) { return null; }
    }

    /** Una riga al minuto, per capire quanto pesa (usage.csv, al massimo qualche giorno). */
    private void log() {
        File f = new File(getFilesDir(), "usage.csv");
        if (f.length() > 400_000) f.delete();
        boolean isNew = !f.exists();
        try (FileWriter w = new FileWriter(f, true)) {
            if (isNew) w.write("time;open;recording;temp;cpu%;ram_free_mb;ram_app_mb;light\n");
            w.write(stamp() + ";" + (device != null ? 1 : 0) + ";" + (clipName != null ? 1 : 0) + ";" + temp + ";" + cpuPct + ";"
                    + ramFree() + ";" + (Debug.getPss() >> 10) + ";" + motion.luma + "\n");
        } catch (IOException ignored) {}
    }

    private long ramFree() {
        ActivityManager.MemoryInfo m = new ActivityManager.MemoryInfo();
        getSystemService(ActivityManager.class).getMemoryInfo(m);
        return m.availMem >> 20;
    }

    private static String stamp() { return new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.ROOT).format(new Date()); }

    // ---------------------------------------------------------------- telecamera

    @SuppressWarnings("deprecation")
    private void openCam() {
        if (checkSelfPermission(android.Manifest.permission.CAMERA) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            problem = t("The camera permission is missing.", "Manca il permesso della telecamera."); retryAt = now() + 5000; return;
        }
        try {
            CameraManager m = getSystemService(CameraManager.class);
            String[] ids = m.getCameraIdList();
            if (ids.length == 0) throw new IOException("no camera");
            CameraCharacteristics ch = m.getCameraCharacteristics(ids[0]);
            int sensor = or(ch.get(CameraCharacteristics.SENSOR_ORIENTATION), 0);
            int disp = wm.getDefaultDisplay().getRotation() * 90;
            boolean front = or(ch.get(CameraCharacteristics.LENS_FACING), 0) == CameraCharacteristics.LENS_FACING_FRONT;
            int auto = front ? (sensor + disp) % 360 : (sensor - disp + 360) % 360;
            int chosen = prefs.getInt("rotate", -1);
            base = chosen < 0 ? auto : chosen;
            fps = pickFps(ch.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES));
            fast = pickFast(ch.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES));
            StreamConfigurationMap map = ch.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
            while (sizeIndex < SIZES.length - 1 && !has(map, SIZES[sizeIndex])) sizeIndex++;
            opening = true;
            m.openCamera(ids[0], new CameraDevice.StateCallback() {
                @Override public void onOpened(CameraDevice d) {
                    if (!opening) { d.close(); return; }
                    opening = false; device = d;
                    wake.acquire();
                    makeSession();
                }
                @Override public void onDisconnected(CameraDevice d) { failed(d, t("Another app took the camera.", "Telecamera presa da un'altra app.")); }
                @Override public void onError(CameraDevice d, int e) { failed(d, t("Camera error (" + e + ").", "Errore della telecamera (" + e + ").")); }
            }, cam);
        } catch (CameraAccessException e) {
            opening = false; retryAt = now() + 15_000;
            problem = t("Camera not available (" + e.getReason() + ").", "Telecamera non disponibile (" + e.getReason() + ").");
            Log.w(TAG, problem, e);
            // succede se il servizio e' ripartito da solo in sottofondo: serve una finestra, anche solo per un attimo
            if (e.getReason() == CameraAccessException.CAMERA_DISABLED) WakeActivity.launch(this);
        } catch (Exception e) {
            opening = false; retryAt = now() + 15_000; problem = t("Camera: ", "Telecamera: ") + e.getMessage(); Log.e(TAG, "apertura", e);
        }
    }

    private static int or(Integer v, int d) { return v == null ? d : v; }

    private static boolean has(StreamConfigurationMap m, int[] s) {
        Size[] l = m == null ? null : m.getOutputSizes(MediaCodec.class);
        if (l == null) return true;
        for (Size x : l) if (x.getWidth() == s[0] && x.getHeight() == s[1]) return true;
        return false;
    }

    /** Circa 15 fotogrammi al secondo, col minimo piu' basso possibile: al buio l'esposizione puo' allungarsi. */
    private static Range<Integer> pickFps(Range<Integer>[] all) {
        Range<Integer> best = null;
        if (all != null) for (Range<Integer> r : all) {
            if (r.getUpper() < FPS) continue;
            if (best == null || r.getUpper() < best.getUpper()
                    || (r.getUpper().equals(best.getUpper()) && r.getLower() < best.getLower())) best = r;
        }
        Log.i(TAG, "fps " + Arrays.toString(all) + " -> " + best);
        return best;
    }

    /** Per la webcam: fino a 30, col minimo piu' basso possibile. A 30 fissi, di sera la stanza veniva quasi nera (provato il 12/12). */
    private static Range<Integer> pickFast(Range<Integer>[] all) {
        Range<Integer> best = null;
        if (all != null) for (Range<Integer> r : all) {
            if (r.getUpper() > 30) continue;
            if (best == null || r.getUpper() > best.getUpper()
                    || (r.getUpper().equals(best.getUpper()) && r.getLower() < best.getLower())) best = r;
        }
        return best;
    }

    private void failed(CameraDevice d, String why) {
        Log.w(TAG, why);
        problem = why; retryAt = now() + 10_000; opening = false;
        if (device == null) d.close(); else closeCam();
    }

    @SuppressWarnings("deprecation")
    private void makeSession() {
        final CameraDevice mine = device;
        try {
            int[] s = SIZES[sizeIndex];
            rec = new Recorder(s[0], s[1], FPS, s[0] * s[1] * 5 / 2, cam, taps, () -> { if (device == mine) smaller("encoder"); });
            rec.prerollUs = prefs.getInt("pre", 0) * 1_000_000L;
            reader = ImageReader.newInstance(AW, AH, ImageFormat.YUV_420_888, 3);
            reader.setOnImageAvailableListener(this::look, cam);
            motion.reset();
            mine.createCaptureSession(Arrays.asList(reader.getSurface(), rec.surface), new CameraCaptureSession.StateCallback() {
                @Override public void onConfigured(CameraCaptureSession cs) {
                    if (device != mine) return;
                    session = cs; sending = false; problem = "";
                    prefs.edit().putInt("size", sizeIndex).apply();
                    repeat(rec.prerollUs > 0);
                }
                @Override public void onConfigureFailed(CameraCaptureSession cs) { if (device == mine) smaller("session refused"); }
            }, cam);
        } catch (Exception e) { Log.e(TAG, "session", e); smaller(String.valueOf(e.getMessage())); }
    }

    /** Questa misura non va: si riprova con quella piu' piccola. */
    private void smaller(String why) {
        Log.w(TAG, SIZES[sizeIndex][0] + "x" + SIZES[sizeIndex][1] + " non va: " + why);
        boolean last = sizeIndex >= SIZES.length - 1;
        closeCam();
        sizeIndex = last ? 0 : sizeIndex + 1;
        retryAt = now() + (last ? 30_000 : 1000);
        if (last) problem = t("The camera accepts no format: ", "La telecamera non accetta nessun formato: ") + why;
    }

    /** L'encoder riceve immagini solo quando serve: da fermo non consuma. */
    private void targets() {
        boolean need = clipName != null || rec.prerollUs > 0 || !taps.isEmpty();
        if (need != sending || fastOn != !taps.isEmpty()) repeat(need);
    }

    private void repeat(boolean video) {
        try {
            CaptureRequest.Builder b = device.createCaptureRequest(CameraDevice.TEMPLATE_RECORD);
            b.addTarget(reader.getSurface());
            if (video) b.addTarget(rec.surface);
            boolean pc = !taps.isEmpty();
            Range<Integer> f = pc && fast != null ? fast : fps;
            if (f != null) b.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, f);
            session.setRepeatingRequest(b.build(), null, cam);
            if (pc != fastOn) rec.bitrate(SIZES[sizeIndex][0] * SIZES[sizeIndex][1] * 5 / (pc ? 1 : 2));
            fastOn = pc;
            sending = video;
        } catch (Exception e) {
            Log.e(TAG, "richiesta", e); problem = t("The camera stopped.", "Telecamera ferma."); retryAt = now() + 10_000; closeCam();
        }
    }

    private void closeCam() {
        opening = false;
        if (clipName != null) endClip();
        if (session != null) try { session.close(); } catch (Exception ignored) {}
        session = null;
        if (device != null) try { device.close(); } catch (Exception ignored) {}
        device = null;
        if (rec != null) rec.release();
        rec = null;
        if (reader != null) reader.close();
        reader = null;
        sending = fastOn = false;
        if (wake.isHeld()) wake.release();
    }

    /** Ogni fotogramma passa di qui: diretta (se qualcuno guarda) e movimento (5 volte al secondo). */
    private void look(ImageReader r) {
        if (r != reader) return;
        try (Image im = r.acquireLatestImage()) {
            if (im == null) return;
            frames++;
            long t = now();
            boolean watched = t - viewed < VIEW;
            if ((watched && t - liveAt >= 90) || wantThumb) {
                byte[] n = nv21(im);
                if (wantThumb) { wantThumb = false; thumb(n); }
                synchronized (frameLock) { live = n; liveId++; liveAt = t; frameLock.notifyAll(); }
            }
            if (t - lastLook < 190) return;
            lastLook = t;
            Image.Plane y = im.getPlanes()[0];
            boolean moved = motion.feed(y.getBuffer(), AW, AH, y.getRowStride(), prefs.getInt("sens", 3));
            if (moved) movedAt = t;
            if (!moved || !armed() || grace()) return;
            lastMove = t;
            if (clipName == null && session != null) beginClip();
            if (alerts.moved(t, prefs.getInt("pause", 5) * 60_000L))
                alert(t("Movement at home", "Movimento in casa"), t("Something moved at " + clock() + ". Tap to look.",
                        "Alle " + clock() + " si è mosso qualcosa. Tocca per guardare."), "rotating_light");
        } catch (IllegalStateException e) { Log.w(TAG, "immagine", e); }
    }

    private static byte[] nv21(Image im) {
        int w = im.getWidth(), h = im.getHeight();
        byte[] o = new byte[w * h * 3 / 2];
        Image.Plane[] p = im.getPlanes();
        ByteBuffer y = p[0].getBuffer();
        for (int j = 0; j < h; j++) { y.position(j * p[0].getRowStride()); y.get(o, j * w, w); }
        ByteBuffer u = p[1].getBuffer(), v = p[2].getBuffer();
        int rs = p[1].getRowStride(), ps = p[1].getPixelStride(), k = w * h;
        for (int j = 0; j < h / 2; j++)
            for (int i = 0; i < w / 2; i++) { int x = j * rs + i * ps; o[k++] = v.get(x); o[k++] = u.get(x); }
        return o;
    }

    private int rotation() { return (base + (prefs.getInt("upside", 0) == 1 ? 180 : 0)) % 360; }
    private boolean mirror() { return prefs.getInt("mirror", 0) == 1; }

    private byte[] jpeg(byte[] n, int quality) {
        int rotation = rotation();
        boolean side = rotation == 90 || rotation == 270;
        ByteArrayOutputStream b = new ByteArrayOutputStream(60_000);
        int w = side ? AH : AW, h = side ? AW : AH;
        byte[] p = Nv21.rotate(n, AW, AH, rotation);
        new YuvImage(mirror() ? Nv21.mirror(p, w, h) : p, ImageFormat.NV21, w, h, null).compressToJpeg(new Rect(0, 0, w, h), quality, b);
        return b.toByteArray();
    }

    // ---------------------------------------------------------------- clip

    private void beginClip() {
        clean();
        clipName = stamp(); clipAt = now(); wantThumb = true;
        rec.start(new File(clipDir(), clipName + ".part"), rotation(), mirror());
        targets();
        Log.i(TAG, "movimento " + Math.round(motion.area * 1000) / 10f + "%: clip " + clipName);
    }

    private void endClip() {
        String n = clipName;
        clipName = null; wantThumb = false;
        if (rec == null) return;
        int sec = rec.stop();
        File part = new File(clipDir(), n + ".part");
        if (sec < 0 || !part.renameTo(new File(clipDir(), n + "_" + sec + ".mp4"))) {
            part.delete(); new File(clipDir(), n + ".jpg").delete();
            Log.w(TAG, "clip " + n + " vuota");
        } else { stored++; Log.i(TAG, "clip " + n + ": " + sec + " s"); }
    }

    private void thumb(byte[] n) {
        if (clipName == null) return;
        try (FileOutputStream o = new FileOutputStream(new File(clipDir(), clipName + ".jpg"))) { o.write(jpeg(n, 70)); }
        catch (IOException e) { Log.w(TAG, "anteprima", e); }
    }

    private File[] list() {
        File[] l = clipDir().listFiles((d, n) -> n.endsWith(".mp4"));
        if (l == null) return new File[0];
        Arrays.sort(l, (a, b) -> b.getName().compareTo(a.getName()));
        return l;
    }

    /** Tetto allo spazio: quando si supera, vanno via le clip piu' vecchie. */
    private void clean() {
        File[] l = list();
        long max = prefs.getInt("space", 1500) * 1048576L, sum = 0;
        for (File f : l) sum += f.length();
        for (int i = l.length - 1; i > 0 && (sum > max || clipDir().getUsableSpace() < MIN_FREE); i--) {
            sum -= l[i].length(); remove(l[i]);
        }
    }

    private boolean remove(File f) {
        new File(clipDir(), f.getName().substring(0, 15) + ".jpg").delete();
        return f.delete();
    }

    /** La pagina sicura, con un certificato per gli indirizzi di adesso (Tailscale arriva dopo il Wi-Fi: si rifa'). */
    private void secure() {
        List<InetAddress> ips = new ArrayList<>();
        try {
            for (NetworkInterface i : Collections.list(NetworkInterface.getNetworkInterfaces()))
                for (InetAddress a : Collections.list(i.getInetAddresses()))
                    if (a instanceof Inet4Address && !a.isLoopbackAddress() && !a.isLinkLocalAddress()) ips.add(a);
        } catch (SocketException ignored) {}
        String key = ips.toString();
        if (key.equals(tlsFor) && webTls != null) return;
        try {
            Web w = new Web(this, null, PORT_TLS, ips.isEmpty() ? null : tls.context(ips));
            if (ips.isEmpty()) { w.close(); return; }
            if (webTls != null) webTls.close();
            webTls = w; tlsFor = key;
        } catch (Exception e) {
            if (webTls != null) { webTls.close(); webTls = null; tlsFor = ""; secure(); return; }  // porta ancora occupata dal vecchio
            Log.w(TAG, "pagina sicura", e);
        }
    }

    @Override public void intercom(Ws ws) { intercom.session(ws); }

    @Override public byte[] profile(boolean apple) {
        try { return apple ? tls.profile() : tls.ca(); } catch (Exception e) { Log.w(TAG, "profilo", e); return null; }
    }

    // ---------------------------------------------------------------- pallini: rosso telecamera, arancione microfono, blu altoparlante

    private void showDot(boolean on) {
        ui.post(() -> dot = light(dot, on, 0xFFFF3B30, 0));
    }

    private void showAudio(boolean mic, boolean speaker) {
        ui.post(() -> { micDot = light(micDot, mic, 0xFFFF9F0A, 1); spkDot = light(spkDot, speaker, 0xFF0A84FF, 2); });
    }

    /** Un pallino sopra tutte le app, in alto a destra (slot 0 il piu' a destra). Sul thread principale. */
    private View light(View dot, boolean on, int color, int slot) {
        if (on == (dot != null)) return dot;
        try {
            if (!on) { wm.removeView(dot); return null; }
            if (!Settings.canDrawOverlays(this)) return null;
            View v = new View(this);
            android.graphics.drawable.GradientDrawable g = new android.graphics.drawable.GradientDrawable();
            g.setShape(android.graphics.drawable.GradientDrawable.OVAL);
            g.setColor(color); g.setStroke(2, 0xAA000000);
            v.setBackground(g);
            int px = Math.round(12 * getResources().getDisplayMetrics().density);
            WindowManager.LayoutParams p = new WindowManager.LayoutParams(px, px, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                            | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                    PixelFormat.TRANSLUCENT);
            p.gravity = Gravity.TOP | Gravity.END; p.x = px / 2 + slot * px * 3 / 2; p.y = px / 2;
            wm.addView(v, p);
            return v;
        } catch (Exception e) { Log.w(TAG, "pallino", e); return dot; }
    }

    // ---------------------------------------------------------------- per la pagina web e la finestra

    @Override public String code() { return prefs.getString("code", ""); }
    @Override public String view() { return prefs.getString("view", ""); }
    @Override public String session() { return prefs.getString("session", ""); }
    @Override public InputStream asset(String n) throws IOException { return getAssets().open(n); }
    @Override public File clipDir() { return new File(getFilesDir(), "clip"); }

    @Override public String state() {
        long used = 0; File[] l = list();
        for (File f : l) used += f.length();
        int wait = armed() && grace() ? (int) (prefs.getInt("exit", 30) - (now() - armedAt) / 1000) : 0;
        int[] s = SIZES[sizeIndex];
        return "{\"armed\":" + armed() + ",\"locked\":" + locked() + ",\"password\":" + hasPassword() + ",\"manual\":" + manual()
                + ",\"exit\":" + prefs.getInt("exit", 30) + ",\"lang\":\"" + prefs.getString("lang", "") + "\"" + ",\"open\":" + (device != null) + ",\"recording\":" + (clipName != null)
                + ",\"wait\":" + Math.max(0, wait) + ",\"sens\":" + prefs.getInt("sens", 3) + ",\"pre\":" + prefs.getInt("pre", 0)
                + ",\"mirror\":" + prefs.getInt("mirror", 0) + ",\"upside\":" + prefs.getInt("upside", 0)
                + ",\"rotate\":" + prefs.getInt("rotate", -1) + ",\"motion\":" + Math.round(motion.area * 1000) / 10f
                + ",\"light\":" + (device != null ? motion.luma : -1) + ",\"temp\":" + temp + ",\"cpu\":" + cpuPct + ",\"ram\":" + ramFree()
                + ",\"ver\":\"" + MainActivity.VERSION + "\",\"fps\":" + seenFps + ",\"need\":" + Motion.need(prefs.getInt("sens", 3)) * 100
                + ",\"moved\":" + (movedAt == 0 ? -1 : (now() - movedAt) / 1000) + ",\"jump\":" + motion.lightJump + ",\"box\":" + box()
                + ",\"pc\":" + taps.size() + ",\"model\":\"" + Build.MODEL.replace("\\", "").replace("\"", "") + "\""
                + ",\"video\":\"" + s[0] + "x" + s[1] + "\",\"clips\":" + l.length + ",\"used\":" + (used >> 20)
                + ",\"max\":" + prefs.getInt("space", 1500) + ",\"free\":" + (clipDir().getUsableSpace() >> 20)
                + ",\"alerts\":" + prefs.getInt("alerts", 0) + ",\"pause\":" + prefs.getInt("pause", 5)
                + ",\"topic\":\"" + prefs.getString("topic", "") + "\",\"sent\":\"" + alerts.status + "\""
                + ",\"tls\":" + (webTls != null ? PORT_TLS : 0) + ",\"listen\":" + intercom.listening() + ",\"talk\":" + intercom.talking()
                + ",\"mic\":" + intercom.micAllowed() + ",\"fp\":\"" + fingerprint() + "\""
                + ",\"problem\":\"" + problem.replace("\\", "").replace("\"", "'").replace("\n", " ") + "\"}";
    }

    /** Dove si muove qualcosa, in percentuale dell'immagine come la si vede (girata e specchiata): [sinistra, alto, destra, basso]. */
    private String box() {
        float[] b = motion.box;
        if (b == null || device == null) return "null";
        float x0 = b[0], y0 = b[1], x1 = b[2], y1 = b[3], t;
        switch (rotation()) {
            case 90: t = x0; x0 = 1 - y1; float u = x1; x1 = 1 - y0; y0 = t; y1 = u; break;
            case 180: t = x0; x0 = 1 - x1; x1 = 1 - t; t = y0; y0 = 1 - y1; y1 = 1 - t; break;
            case 270: t = y0; float v = y1; y0 = 1 - x1; y1 = 1 - x0; x0 = t; x1 = v; break;
        }
        if (mirror()) { t = x0; x0 = 1 - x1; x1 = 1 - t; }
        return "[" + Math.round(x0 * 100) + "," + Math.round(y0 * 100) + "," + Math.round(x1 * 100) + "," + Math.round(y1 * 100) + "]";
    }

    private static final byte[] AUD = {0, 0, 0, 1, 9, (byte) 0xF0};      // chiude il fotogramma: chi decodifica non aspetta il prossimo

    /** Il video per il PC. Gira sul thread del collegamento; se la rete non sta dietro si saltano fotogrammi fino al prossimo chiave. */
    @Override public boolean stream(OutputStream out) throws IOException, InterruptedException {
        java.util.concurrent.ArrayBlockingQueue<byte[]> q = new java.util.concurrent.ArrayBlockingQueue<>(20);
        boolean[] skip = {true};
        Recorder.Tap tap = (data, key) -> {
            if (skip[0] && !key) return;
            skip[0] = !q.offer(data);
        };
        taps.add(tap);
        cam.post(() -> { retryAt = 0; if (session != null) targets(); });
        try {
            byte[] f = q.poll(10, java.util.concurrent.TimeUnit.SECONDS);
            if (f == null) return false;
            int turn = rotation(); boolean flip = mirror();
            out.write(("HTTP/1.1 200 X\r\nContent-Type: video/h264\r\nCache-Control: no-store\r\nConnection: close\r\nX-Rotate: " + turn
                    + "\r\nX-Mirror: " + (flip ? 1 : 0) + "\r\n\r\n").getBytes("UTF-8"));
            // girata o specchiata mentre va: si chiude, il PC si ricollega e legge le intestazioni nuove
            while (f != null && turn == rotation() && flip == mirror()) {
                out.write(f); out.write(AUD); out.flush();
                f = q.poll(5, java.util.concurrent.TimeUnit.SECONDS);
            }
            return true;
        } finally { taps.remove(tap); }
    }

    @Override public String clips() {
        StringBuilder b = new StringBuilder("[");
        for (File f : list()) {
            String n = f.getName(); int u = n.indexOf('_');
            b.append(b.length() > 1 ? "," : "").append("{\"f\":\"").append(n).append("\",\"s\":")
                    .append(u < 0 ? "0" : n.substring(u + 1, n.length() - 4)).append(",\"kb\":").append(f.length() >> 10).append("}");
        }
        return b.append("]").toString();
    }

    private String fp = "";
    private String fingerprint() {
        if (fp.isEmpty()) try { fp = tls.fingerprint(); } catch (Exception ignored) {}
        return fp;
    }

    @Override public boolean set(String k, String v) {
        if (k.equals("lang")) {
            if (!v.equals("it") && !v.equals("en")) return false;
            prefs.edit().putString("lang", v).apply();
            return true;
        }
        int n;
        try { n = Integer.parseInt(v); } catch (NumberFormatException e) { return false; }
        switch (k) {
            case "armed":
                return arm(n == 1);
            case "locked":
                if (!hasPassword()) return false;
                prefs.edit().putBoolean("locked", n == 1).apply();
                ui.post(this::showLock);
                return true;
            case "manual": prefs.edit().putBoolean("manual", n == 1).apply(); return true;
            case "test":
                alerts.status = "sending";
                alerts.send(t("EchoPad test", "Prova di EchoPad"), t("If you can read this, alerts work.", "Se leggi questo, gli avvisi funzionano."), "white_check_mark", link());
                return true;
            case "mirror": case "upside": case "alerts": if (n != 0 && n != 1) return false; break;
            case "pause": if (n < 1 || n > 60) return false; break;
            case "sens": if (n < 1 || n > 5) return false; break;
            case "rotate": if (n != -1 && n != 0 && n != 90 && n != 180 && n != 270) return false; break;
            case "pre": if (n != 0 && n != 5) return false; break;
            case "exit": if (n < 0 || n > 300) return false; break;
            case "space": if (n < 100 || n > 2000) return false; break;
            default: return false;
        }
        prefs.edit().putInt(k, n).apply();
        if (k.equals("rotate") || k.equals("pre")) cam.post(() -> { closeCam(); retryAt = 0; });
        return true;
    }

    /** Dal telefono: chi ha gia' il codice della pagina puo' anche cambiare la password (serve se la si dimentica). */
    @Override public boolean password(String p) {
        if (!Lock.valid(p)) return false;
        prefs.edit().putString("password", Lock.make(p)).apply();
        return true;
    }

    /** Alarm on: EchoPad locks at once, the camera starts counting after the exit time. Alarm off: it unlocks too. */
    private boolean arm(boolean on) {
        if (on && !hasPassword()) return false;
        if (on && !armed()) { armedAt = now(); alerts.reset(); }
        prefs.edit().putBoolean("armed", on).putBoolean("locked", on).apply();
        getSystemService(NotificationManager.class).notify(1, note());
        ui.post(this::showLock);
        return true;
    }

    // ---------------------------------------------------------------- lock screen (main thread)

    /** Once a second while locked: the keypad is there, and EchoPad is the app behind it (its page rings the alarms). */
    private void guard() {
        try {
            showLock();
            if (locked() && !MainActivity.front && now() - frontAt > 5000 && Settings.canDrawOverlays(this)) {
                frontAt = now();
                toEchoPad();
            }
        } catch (RuntimeException e) { Log.e(TAG, "guard", e); }
        ui.postDelayed(this::guard, 1000);
    }

    /** Switched off from the tab: no service, no page for the phone. Never while the alarm or the lock is on. */
    boolean off() {
        if (armed() || locked()) return false;
        prefs.edit().putBoolean("on", false).putBoolean("manual", false).apply();
        stopSelf();
        return true;
    }

    private void toEchoPad() {
        startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION));
    }

    private boolean choosing;               // the screen on now is the one to choose a password, not the lock

    private void showLock() {
        boolean want = locked();
        if (want && choosing) { screen.hide(); screen = null; choosing = false; }
        if (want && screen == null && Settings.canDrawOverlays(this)) {
            screen = new LockScreen(this, false, new LockScreen.Host() {
                @Override public String title() { return armed() ? (grace() ? "Leave the room" : "Alarm on") : "Locked"; }
                @Override public String info() {
                    int w = lock.pause(now());
                    if (w > 0) return "Too many tries. Wait " + w + " s.";
                    if (armed() && grace()) return "Starts watching in " + Math.max(1, prefs.getInt("exit", 30) - (now() - armedAt) / 1000) + " s.";
                    if (!problem.isEmpty() && armed()) return problem;
                    return manual() || clipName != null ? "Recording. Type the password to unlock." : "Type the password to unlock.";
                }
                @Override public String enter(String p) {
                    if (lock.pause(now()) > 0) return "";
                    if (!lock.check(prefs.getString("password", ""), p, now())) {
                        if (lock.fails() == 5) alert(t("Wrong password, 5 times", "Password sbagliata 5 volte"),
                                t("Someone is trying to unlock EchoPad.", "Qualcuno sta provando a sbloccare EchoPad."), "rotating_light");
                        return "Wrong password";
                    }
                    if (armed()) alert(t("Alarm turned off", "Allarme spento"), t("With the password, on EchoPad, at " + clock() + ".",
                            "Con la password, su EchoPad, alle " + clock() + "."), "unlock");
                    arm(false);
                    return null;
                }
                @Override public void cancel() {}
            });
            screen.show();
            for (View d : new View[]{dot, micDot, spkDot})   // the dots stay on top
                if (d != null) { wm.removeView(d); wm.addView(d, d.getLayoutParams()); }
            MainActivity.locked(true);
        } else if (!want && screen != null && !choosing) {
            screen.hide(); screen = null;
            MainActivity.locked(false);
        } else if (screen != null) screen.refresh();
    }

    /** Choosing or changing the password, on the keypad: the old one (if there is one), the new one, the new one again. */
    void choosePassword(String then) {         // then = what to turn on at the end: "armed", "locked" or nothing
        ui.post(() -> {
            if (locked() || screen != null || !Settings.canDrawOverlays(this)) return;
            choosing = true;
            screen = new LockScreen(this, true, new LockScreen.Host() {
                boolean old = hasPassword(); String first;
                @Override public String title() { return old ? "Current password" : first == null ? "Choose a password" : "Type it again"; }
                @Override public String info() {
                    int w = lock.pause(now());
                    if (old && w > 0) return "Too many tries. Wait " + w + " s.";
                    return old ? "Then you can choose a new one." : "It unlocks EchoPad and turns the alarm off. " + Lock.MIN + " to " + Lock.MAX + " digits.";
                }
                @Override public String enter(String p) {
                    if (old) {
                        if (!lock.check(prefs.getString("password", ""), p, now())) return "Wrong password";
                        old = false;
                    } else if (first == null) first = p;
                    else if (!first.equals(p)) { first = null; return "They don't match: start again"; }
                    else { password(p); close(); if (!then.isEmpty()) set(then, "1"); }
                    return null;
                }
                @Override public void cancel() { close(); }
                private void close() { screen.hide(); screen = null; choosing = false; }
            });
            screen.show();
        });
    }

    /** The newest picture without waiting, for the tab: "number,base64", or "" if there is nothing newer. Keeps the camera on. */
    String peek(long after) {
        viewed = now();
        byte[] n; long id;
        synchronized (frameLock) {
            if (live == null || liveId <= after || now() - liveAt > 2000) return "";
            id = liveId; n = live;
        }
        return id + "," + android.util.Base64.encodeToString(jpeg(n, 55), android.util.Base64.NO_WRAP);
    }

    @Override public boolean delete(String f) {
        return Web.CLIP.matcher(f).matches() && f.endsWith(".mp4") && remove(new File(clipDir(), f));
    }

    @Override public byte[] frame(long after, long[] id) throws InterruptedException {
        boolean asleep = now() - viewed >= VIEW;
        viewed = now();
        byte[] n;
        synchronized (frameLock) {
            if (asleep && now() - liveAt > 2000) after = liveId;            // niente immagini vecchie alla prima richiesta
            else if (after > liveId) after = -1;                             // la pagina viene da prima di un riavvio
            long end = now() + 6000;
            while ((live == null || liveId <= after) && now() < end) frameLock.wait(Math.max(1, end - now()));
            if (live == null || liveId <= after) return null;
            id[0] = liveId;
            if (liveJpegId == liveId) return liveJpeg;
            n = live;
        }
        byte[] j = jpeg(n, 60);
        synchronized (frameLock) { liveJpeg = j; liveJpegId = id[0]; }
        return j;
    }

    static List<String> addresses() {
        List<String> l = new ArrayList<>();
        try {
            for (NetworkInterface i : Collections.list(NetworkInterface.getNetworkInterfaces()))
                for (InetAddress a : Collections.list(i.getInetAddresses()))
                    if (a instanceof Inet4Address && !a.isLoopbackAddress() && !a.isLinkLocalAddress()) l.add("http://" + a.getHostAddress() + ":" + PORT);
        } catch (SocketException ignored) {}
        return l;
    }
}
