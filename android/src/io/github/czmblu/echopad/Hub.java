package io.github.czmblu.echopad;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import java.util.regex.*;

/**
 * EchoPad Control served by this device, on port 8766 (16/12/2026), so that it opens even when the PC is off: it keeps a copy of the
 * pages, passes the commands on to the PC while it answers, and wakes it up (Wake-on-LAN) when it doesn't.
 * Who may enter: whoever has EchoPad's code, the same as on the PC. Plain Java, tested on a computer too (tests/HubTest.java).
 */
final class Hub {
    static final int PORT = 8766;

    interface Host {
        String pc();                                // "http://PC:8765/?k=code", or "" if there is no PC yet
        File dir();                                 // where the copies stay
        List<String> addresses();                   // this device's IPv4 addresses
        String security();                          // JSON: {"on":true,"armed":false,...}
        void wake(byte[] packet, String broadcast) throws IOException;
    }

    /** What Control may ask the PC for; everything else isn't passed on. */
    private static final Pattern PASS = Pattern.compile("/api/(control/(?!state$|wake$)[a-z_]+(/live\\.jpg)?|privacy|assistant/mic|assistant/mode/[a-z_]+)");
    private static final String[] FILES = {"control.html", "phone.html", "virtual.html", "control-180.png", "control-192.png", "control-512.png"};

    private final Host host;
    private final ServerSocket server;
    private final ThreadPoolExecutor pool = new ThreadPoolExecutor(2, 24, 30, TimeUnit.SECONDS, new SynchronousQueue<>());
    private volatile boolean stop;
    private volatile long wokenAt = Long.MIN_VALUE / 2, lastOk = Long.MIN_VALUE / 2, lastSync = Long.MIN_VALUE / 2, askedAt = Long.MIN_VALUE / 2;
    private volatile String lastState = "", downState = "";
    private final Object syncLock = new Object(), askLock = new Object();

    Hub(Host host, InetAddress bind, int port) throws IOException {
        this.host = host;
        server = new ServerSocket();
        server.setReuseAddress(true);
        server.bind(new InetSocketAddress(bind, port), 16);
        thread("hub", this::loop);
        thread("hub-sync", () -> { while (!stop) { sync(0); pause(120_000); } });
    }

    private static void thread(String name, Runnable r) { Thread t = new Thread(r, name); t.setDaemon(true); t.start(); }

    void close() {
        stop = true;
        try { server.close(); } catch (IOException ignored) {}
        pool.shutdownNow();
    }

    private static long now() { return System.nanoTime() / 1_000_000; }
    private static void pause(long ms) { try { Thread.sleep(ms); } catch (InterruptedException ignored) {} }

    private void loop() {
        while (!stop) {
            Socket s;
            try { s = server.accept(); } catch (IOException e) { if (stop) return; pause(200); continue; }
            try { pool.execute(() -> serve(s)); } catch (RejectedExecutionException e) { try { s.close(); } catch (IOException ignored) {} }
        }
    }

    private void serve(Socket s) {
        try (Socket c = s) {
            c.setSoTimeout(15000);
            c.setTcpNoDelay(true);
            InputStream in = new BufferedInputStream(c.getInputStream());
            OutputStream out = new BufferedOutputStream(c.getOutputStream(), 32768);
            while (!stop && one(in, out, c.getInetAddress().getHostAddress())) out.flush();
            out.flush();
        } catch (IOException ignored) {}
    }

    // ---------------------------------------------------------------- the PC

    private String code() { Matcher m = Pattern.compile("[?&]k=([^&]+)").matcher(host.pc()); return m.find() ? m.group(1) : ""; }
    private String base() { int q = host.pc().indexOf("/?"); return q > 0 ? host.pc().substring(0, q) : ""; }

    private HttpURLConnection open(String path, int connect, int read) throws IOException {
        if (base().isEmpty()) throw new IOException("no PC");
        HttpURLConnection c = (HttpURLConnection) new URL(base() + path).openConnection(Proxy.NO_PROXY);
        c.setConnectTimeout(connect);
        c.setReadTimeout(read);
        c.setUseCaches(false);
        c.setRequestProperty("X-Token", code());
        return c;
    }

    private static byte[] all(InputStream in, int max) throws IOException {
        if (in == null) return new byte[0];
        try (InputStream i = in) {
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            byte[] t = new byte[16384];
            for (int n; (n = i.read(t)) > 0; ) { b.write(t, 0, n); if (b.size() > max) throw new IOException("too big"); }
            return b.toByteArray();
        }
    }

    /** Copies from the PC what changed, at most every `every` ms. Without a PC the old copies stay. */
    private void sync(long every) {
        synchronized (syncLock) {
            if (now() - lastSync < every) return;
            try {
                String lan = "", vpn = "";
                for (String a : host.addresses()) if (vpn(a)) vpn = a; else if (lan.isEmpty()) lan = a;
                HttpURLConnection c = open("/api/hub", 800, 8000);
                c.setRequestProperty("X-Hub", lan + "," + vpn);
                if (c.getResponseCode() != 200) { c.disconnect(); return; }
                String info = new String(all(c.getInputStream(), 65536), StandardCharsets.UTF_8);
                host.dir().mkdirs();
                for (String f : FILES) {
                    String want = text(info, f);
                    if (want.isEmpty() || want.equals(sha1(load(f)))) continue;
                    HttpURLConnection d = open("/api/hub/" + f, 800, 15000);
                    if (d.getResponseCode() == 200) { byte[] b = all(d.getInputStream(), 8_000_000); if (want.equals(sha1(b))) save(f, b); }
                }
                save("pc.json", info.getBytes(StandardCharsets.UTF_8));
                lastSync = now();
            } catch (IOException ignored) {}
        }
    }

    static boolean vpn(String ip) {
        String[] p = ip.split("\\.");
        try { return p.length == 4 && p[0].equals("100") && Integer.parseInt(p[1]) >= 64 && Integer.parseInt(p[1]) < 128; } catch (NumberFormatException e) { return false; }
    }

    private static String text(String json, String key) {
        Matcher m = Pattern.compile("\"" + Pattern.quote(key) + "\": ?\"([^\"]*)\"").matcher(json);
        return m.find() ? m.group(1) : "";
    }

    private static String sha1(byte[] b) {
        if (b == null) return "";
        try {
            StringBuilder s = new StringBuilder();
            for (byte x : MessageDigest.getInstance("SHA-1").digest(b)) s.append(String.format("%02x", x));
            return s.toString();
        } catch (java.security.GeneralSecurityException e) { return ""; }
    }

    private byte[] load(String f) {
        try { return all(new FileInputStream(new File(host.dir(), f)), 8_000_000); } catch (IOException e) { return null; }
    }

    private void save(String f, byte[] b) throws IOException {
        File t = new File(host.dir(), f + ".tmp");
        try (FileOutputStream o = new FileOutputStream(t)) { o.write(b); }
        if (!t.renameTo(new File(host.dir(), f))) throw new IOException("rename");
    }

    /** The PC's state for Control, or what is known without it: "off", "starting" or "login" (on, but EchoPad isn't running). */
    private String state(String phone, String agent) {
        if (base().isEmpty()) return "{\"hub\":true,\"pc\":\"none\",\"security\":" + host.security() + "}";
        synchronized (askLock) {                                 // a PC that is off takes a while to say so: one try is enough for everyone
            if (now() - askedAt < 1200 && !downState.isEmpty()) return downState;
        }
        try {
            HttpURLConnection c = open("/api/control/state", 900, 6000);
            c.setRequestProperty("X-Hub-Phone", phone);
            if (agent != null) c.setRequestProperty("User-Agent", agent);
            int r = c.getResponseCode();
            String s = new String(all(r == 200 ? c.getInputStream() : c.getErrorStream(), 1_000_000), StandardCharsets.UTF_8).trim();
            if (r == 200 && s.startsWith("{") && s.length() > 2) {
                lastOk = now(); wokenAt = Long.MIN_VALUE / 2; downState = "";
                String wol = load("pc.json") == null ? "" : new String(load("pc.json"), StandardCharsets.UTF_8);
                lastState = "{\"hub\":true,\"pc\":\"on\",\"wol\":" + !wol.contains("\"wol\": false") + ",\"security\":" + host.security() + "," + s.substring(1);
                if (now() - lastSync > 120_000) thread("hub-sync1", () -> sync(60_000));
                return lastState;
            }
        } catch (IOException ignored) {}
        if (now() - lastOk < 5000 && !lastState.isEmpty()) return lastState;          // one lost answer isn't a PC that is off
        boolean up = false;
        try { up = InetAddress.getByName(new URL(base()).getHost()).isReachable(700); } catch (IOException ignored) {}
        long since = now() - wokenAt;
        byte[] j = load("pc.json");
        String info = j == null ? "" : new String(j, StandardCharsets.UTF_8);
        String s = "{\"hub\":true,\"pc\":\"" + (up ? "login" : since < 150_000 ? "starting" : "off") + "\",\"wake\":" + !text(info, "mac").isEmpty()
                + ",\"wol\":" + !info.contains("\"wol\": false") + ",\"tried\":" + (since < 900_000 ? since / 1000 : -1) + ",\"security\":" + host.security() + "}";
        synchronized (askLock) { downState = s; askedAt = now(); }
        return s;
    }

    /** Wake-on-LAN: 6 times FF, then 16 times the card's address. */
    static byte[] magic(String mac) {
        String[] p = mac.split(":");
        if (p.length != 6) return null;
        byte[] b = new byte[102];
        try {
            for (int i = 0; i < 6; i++) b[i] = (byte) 255;
            for (int i = 6; i < 102; i++) b[i] = (byte) Integer.parseInt(p[i % 6], 16);
        } catch (NumberFormatException e) { return null; }
        return b;
    }

    private boolean wake() {
        byte[] j = load("pc.json");
        if (j == null) return false;
        String info = new String(j, StandardCharsets.UTF_8), to = text(info, "broadcast");
        byte[] b = magic(text(info, "mac"));
        if (b == null) return false;
        wokenAt = now();
        synchronized (askLock) { downState = ""; }
        thread("wake", () -> {
            for (int i = 0; i < 4 && !stop; i++) {
                try { host.wake(b, to.isEmpty() ? "255.255.255.255" : to); } catch (IOException ignored) {}
                pause(i < 2 ? 400 : 5000);
            }
        });
        return true;
    }

    // ---------------------------------------------------------------- the phone

    private static String line(InputStream in) throws IOException {
        StringBuilder b = new StringBuilder();
        int c;
        while ((c = in.read()) >= 0 && c != '\n') {
            if (c != '\r') b.append((char) c);
            if (b.length() > 8192) throw new IOException("line too long");
        }
        return c < 0 && b.length() == 0 ? null : b.toString();
    }

    private boolean one(InputStream in, OutputStream out, String phone) throws IOException {
        String first = line(in);
        if (first == null) return false;
        String[] p = first.split(" ");
        if (p.length < 3) return false;
        Map<String, String> head = new HashMap<>();
        for (int i = 0; ; i++) {
            String l = line(in);
            if (l == null || i > 60) return false;
            if (l.isEmpty()) break;
            int k = l.indexOf(':');
            if (k > 0) head.put(l.substring(0, k).trim().toLowerCase(Locale.ROOT), l.substring(k + 1).trim());
        }
        String path = p[1], query = "";
        int q = path.indexOf('?');
        if (q >= 0) { query = path.substring(q + 1); path = path.substring(0, q); }
        int len = 0;
        try { len = Integer.parseInt(head.getOrDefault("content-length", "0")); } catch (NumberFormatException ignored) {}
        if (len < 0 || len > 8192 || head.containsKey("transfer-encoding")) { send(out, 413, "text/plain", "too big"); return false; }
        byte[] body = new byte[len];
        for (int n = 0; n < len; ) { int r = in.read(body, n, len - n); if (r < 0) return false; n += r; }
        boolean keep = !"close".equalsIgnoreCase(head.get("connection")), post = p[0].equals("POST");
        if (!post && !p[0].equals("GET")) { send(out, 405, "text/plain", "no"); return false; }

        if (!post && path.matches("/control-(180|192|512)\\.png|/apple-touch-icon\\.png")) {       // icons: nothing secret
            byte[] b = load(path.startsWith("/control") ? path.substring(1) : "control-180.png");
            if (b == null) send(out, 404, "text/plain", "not found"); else send(out, 200, "image/png", b);
            return keep;
        }
        String code = code(), given = head.get("x-token");
        if (given == null) { Matcher m = Pattern.compile("(?:^|&)k=([^&]*)").matcher(query); given = m.find() ? m.group(1) : ""; }
        if (code.isEmpty() || !MessageDigest.isEqual(given.getBytes(StandardCharsets.UTF_8), code.getBytes(StandardCharsets.UTF_8))) {
            pause(300);
            if (path.startsWith("/api/")) send(out, 403, "application/json", "{\"ok\":false}");
            else send(out, 403, "text/html; charset=utf-8", note("Wrong or old code", "On the PC, open EchoPad Control, <b>Connect a device</b>, pick <b>Control for phones</b> and scan the QR code again."));
            return false;
        }
        if (path.equals("/api/control/state") && !post) { send(out, 200, "application/json", state(phone, head.get("user-agent"))); return keep; }
        if (path.equals("/api/control/wake") && post) {
            boolean ok = wake();
            send(out, 200, "application/json", ok ? "{\"ok\":true}" : "{\"ok\":false,\"error\":\"Turn the PC on by hand once, so this device can learn how to wake it\"}");
            return keep;
        }
        if (PASS.matcher(path).matches()) { pass(out, p[0], p[1], head, body, phone); return keep; }
        if (post) { send(out, 404, "application/json", "{\"ok\":false}"); return keep; }
        switch (path) {
            case "/": case "/control": sync(3000); file(out, "control.html"); return keep;
            case "/virtual": file(out, "phone.html"); return keep;
            case "/virtual.html": file(out, "virtual.html"); return keep;
            case "/control.webmanifest":
                send(out, 200, "application/manifest+json", "{\"id\":\"/control\",\"name\":\"Control\",\"short_name\":\"Control\",\"start_url\":\"/control?k=" + code
                        + "\",\"scope\":\"/\",\"display\":\"standalone\",\"background_color\":\"#070b10\",\"theme_color\":\"#070b10\",\"icons\":["
                        + "{\"src\":\"/control-192.png\",\"sizes\":\"192x192\",\"type\":\"image/png\"},{\"src\":\"/control-512.png\",\"sizes\":\"512x512\",\"type\":\"image/png\"}]}");
                return keep;
        }
        send(out, 404, "text/plain", "not found");
        return keep;
    }

    /** One of Control's requests, handed to the PC as it is. */
    private void pass(OutputStream out, String method, String target, Map<String, String> head, byte[] body, String phone) throws IOException {
        int r;
        byte[] b;
        String type, frame;
        try {
            HttpURLConnection c = open(target, 900, 12000);
            c.setRequestMethod(method);
            c.setRequestProperty("X-Hub-Phone", phone);
            if (head.get("content-type") != null) c.setRequestProperty("Content-Type", head.get("content-type"));
            if (method.equals("POST")) {
                c.setDoOutput(true);
                c.setFixedLengthStreamingMode(body.length);
                try (OutputStream o = c.getOutputStream()) { o.write(body); }
            }
            r = c.getResponseCode();
            b = all(r < 400 ? c.getInputStream() : c.getErrorStream(), 4_000_000);
            type = c.getContentType();
            frame = c.getHeaderField("X-Frame");
        } catch (IOException e) {
            send(out, 503, "application/json", "{\"ok\":false,\"error\":\"The PC isn't answering\"}");
            return;
        }
        send(out, r, type == null ? "application/json" : type, b, frame != null && frame.matches("\\d+") ? "X-Frame: " + frame + "\r\n" : "");
    }

    private void file(OutputStream out, String name) throws IOException {
        byte[] b = load(name);
        if (b != null) send(out, 200, "text/html; charset=utf-8", b);
        else send(out, 503, "text/html; charset=utf-8", note("Almost ready", "Turn the PC on once: this device still has to copy Control from it. Then it opens even when the PC is off."));
    }

    private static String note(String title, String text) {
        return "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">"
                + "<title>Control</title><style>html,body{margin:0;height:100%;background:#070b10;color:#bfeaff;font:17px/1.5 system-ui,sans-serif}main{min-height:100%;box-sizing:border-box;"
                + "padding:28px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}h1{font-size:24px;color:#fff}p{max-width:340px;margin:0}</style></head><body><main><h1>"
                + title + "</h1><p>" + text + "</p></main></body></html>";
    }

    private static void send(OutputStream out, int code, String type, String s) throws IOException { send(out, code, type, s.getBytes(StandardCharsets.UTF_8), ""); }
    private static void send(OutputStream out, int code, String type, byte[] b) throws IOException { send(out, code, type, b, ""); }
    private static void send(OutputStream out, int code, String type, byte[] b, String extra) throws IOException {
        out.write(("HTTP/1.1 " + code + " X\r\nContent-Type: " + type + "\r\nContent-Length: " + b.length
                + "\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\n" + extra + "\r\n").getBytes(StandardCharsets.UTF_8));
        out.write(b);
    }
}
