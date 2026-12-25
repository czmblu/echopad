package io.github.czmblu.echopad;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import java.util.regex.Pattern;

/** Piccolo server web: la pagina da aprire dal telefono. Java puro, si prova anche sul PC (prove/ProvaWeb.java). */
final class Web {
    interface Host {
        String code();                              // codice da scrivere la prima volta
        String session();                           // valore del cookie di chi e' entrato
        String view();                              // chiave del PC: puo' solo guardare (stato, immagini, video)
        /** Video H.264 in diretta finche' chi guarda non se ne va; false se la telecamera non parte (non ha scritto niente). */
        boolean stream(OutputStream out) throws IOException, InterruptedException;
        InputStream asset(String name) throws IOException;
        String state();                             // JSON
        String clips();                             // JSON
        boolean set(String key, String value);
        boolean delete(String clip);
        boolean password(String p);
        File clipDir();
        /** Un fotogramma JPEG piu' nuovo di `after` (aspetta un po'); null se non arriva. id[0] = numero del fotogramma. */
        byte[] frame(long after, long[] id) throws InterruptedException;
        /** Citofono (18/12/2026): ascoltare e parlare finche' la pagina resta collegata. */
        void intercom(Ws ws) throws IOException;
        /** La CA della pagina sicura: profilo per iPhone (apple) o certificato da solo (Android, PC); null se non c'e'. */
        byte[] profile(boolean apple);
    }

    static final Pattern CLIP = Pattern.compile("\\d{8}-\\d{6}(_\\d{1,4})?\\.(mp4|jpg)");
    private static final Object GATE = new Object();

    private final Host host;
    private final ServerSocket server;
    private final ThreadPoolExecutor pool = new ThreadPoolExecutor(2, 24, 30, TimeUnit.SECONDS, new SynchronousQueue<>());
    private volatile boolean stop;

    Web(Host host, InetAddress bind, int port) throws IOException { this(host, bind, port, null); }

    /** Con un SSLContext: la pagina sicura (https), che serve all'iPhone per dare il microfono alla pagina. */
    Web(Host host, InetAddress bind, int port, javax.net.ssl.SSLContext tls) throws IOException {
        this.host = host;
        server = tls == null ? new ServerSocket() : tls.getServerSocketFactory().createServerSocket();
        server.setReuseAddress(true);
        server.bind(new InetSocketAddress(bind, port), 16);
        Thread t = new Thread(this::loop, "web");
        t.setDaemon(true);
        t.start();
    }

    void close() {
        stop = true;
        try { server.close(); } catch (IOException ignored) {}
        pool.shutdownNow();
    }

    private void loop() {
        while (!stop) {
            Socket s;
            try { s = server.accept(); } catch (IOException e) { if (stop) return; pause(200); continue; }
            try { pool.execute(() -> serve(s)); } catch (RejectedExecutionException e) { quiet(s); }
        }
    }

    private static void pause(long ms) { try { Thread.sleep(ms); } catch (InterruptedException ignored) {} }
    private static void quiet(Closeable c) { try { c.close(); } catch (IOException ignored) {} }

    private void serve(Socket s) {
        try {
            s.setSoTimeout(15000);
            s.setTcpNoDelay(true);
            InputStream in = new BufferedInputStream(s.getInputStream());
            OutputStream out = new BufferedOutputStream(s.getOutputStream(), 32768);
            while (!stop && one(s, in, out)) out.flush();
            out.flush();
        } catch (IOException ignored) {
        } catch (InterruptedException e) { Thread.currentThread().interrupt();
        } finally { quiet(s); }
    }

    private static String line(InputStream in) throws IOException {
        StringBuilder b = new StringBuilder();
        int c;
        while ((c = in.read()) >= 0 && c != '\n') {
            if (c != '\r') b.append((char) c);
            if (b.length() > 8192) throw new IOException("line too long");
        }
        return c < 0 && b.length() == 0 ? null : b.toString();
    }

    /** Una richiesta. false = chiudere il collegamento. */
    private boolean one(Socket sock, InputStream in, OutputStream out) throws IOException, InterruptedException {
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
        String method = p[0], path = p[1], query = "";
        int q = path.indexOf('?');
        if (q >= 0) { query = path.substring(q + 1); path = path.substring(0, q); }
        int len = 0;
        try { len = Integer.parseInt(head.getOrDefault("content-length", "0")); } catch (NumberFormatException ignored) {}
        if (len < 0 || len > 4096 || head.containsKey("transfer-encoding")) { text(out, 413, "too big"); return false; }
        byte[] body = new byte[len];
        for (int n = 0; n < len; ) { int r = in.read(body, n, len - n); if (r < 0) return false; n += r; }
        boolean keep = !"close".equalsIgnoreCase(head.get("connection"));

        if (path.equals("/login") && method.equals("POST")) { login(out, new String(body, StandardCharsets.UTF_8)); return keep; }
        if (path.equals("/icon.svg")) { asset(out, "security/icon.svg", "image/svg+xml"); return keep; }
        if (path.equals("/apple-touch-icon.png")) { asset(out, "security/icon-180.png", "image/png"); return keep; }
        // il PC collegato (EchoPad Control, webcam): ha una chiave sua, che non comanda niente e non vede il canale degli avvisi
        String view = head.get("x-view");
        if (view != null) {
            if (!method.equals("GET") || host.view().isEmpty() || !same(view, host.view())) { pause(500); text(out, 401, "connect again"); return false; }
            switch (path) {
                case "/api/state":
                    send(out, 200, "application/json", host.state().replaceAll("\"topic\":\"[^\"]*\"", "\"topic\":\"\"").getBytes(StandardCharsets.UTF_8), "");
                    return keep;
                case "/live.jpg": picture(out, args(query)); return keep;
                case "/stream.h264": if (!host.stream(out)) text(out, 503, "no picture"); return false;
            }
            text(out, 404, "not found");
            return keep;
        }
        if (!allowed(head.get("cookie"))) {
            if (path.equals("/")) asset(out, "security/login.html", "text/html; charset=utf-8");
            else text(out, 401, "code needed");
            return keep;
        }
        Map<String, String> args = args(query);
        if (path.equals("/audio") && method.equals("GET")) {          // citofono: WebSocket
            String key = head.get("sec-websocket-key"), origin = head.get("origin"), h = head.get("host");
            if (key == null || !head.getOrDefault("upgrade", "").equalsIgnoreCase("websocket")
                    || origin == null || h == null || !origin.replaceFirst("^https?://", "").equalsIgnoreCase(h)) { text(out, 400, "no"); return false; }
            out.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: "
                    + Ws.accept(key) + "\r\n\r\n").getBytes(StandardCharsets.UTF_8));
            out.flush();
            sock.setSoTimeout(45000);                                    // la pagina manda un segno di vita ogni 10 s
            host.intercom(new Ws(in, out));
            return false;
        }
        if (path.equals("/echopad-security.mobileconfig") || path.equals("/echopad-security.cer")) {
            boolean apple = path.endsWith("config");
            byte[] prof = host.profile(apple);
            if (prof == null) text(out, 404, "not ready");
            else send(out, 200, apple ? "application/x-apple-aspen-config" : "application/x-x509-ca-cert", prof,
                    "Content-Disposition: attachment; filename=\"echopad-security." + (apple ? "mobileconfig" : "cer") + "\"\r\n");
            return keep;
        }
        if (method.equals("POST")) {
            // l'intestazione in piu' impedisce ad altri siti di mandare comandi dal browser di chi e' entrato
            if (!"1".equals(head.get("x-security"))) { text(out, 403, "no"); return keep; }
            boolean ok = path.equals("/api/set") ? host.set(args.getOrDefault("k", ""), args.getOrDefault("v", ""))
                    : path.equals("/api/password") ? host.password(args(new String(body, StandardCharsets.UTF_8)).getOrDefault("p", ""))   // mai nell'indirizzo
                    : path.equals("/api/delete") && host.delete(args.getOrDefault("f", ""));
            text(out, ok ? 200 : 400, ok ? "ok" : "not valid");
            return keep;
        }
        if (!method.equals("GET") && !method.equals("HEAD")) { text(out, 405, "no"); return false; }
        switch (path) {
            case "/": asset(out, "security/index.html", "text/html; charset=utf-8"); return keep;
            case "/api/state": send(out, 200, "application/json", host.state().getBytes(StandardCharsets.UTF_8), ""); return keep;
            // il collegamento alla pagina sicura col codice dentro (dopo il #), cosi' non va riscritto; solo per chi e' gia' entrato
            case "/api/secure": send(out, 200, "text/plain; charset=utf-8", ("#c=" + host.code()).getBytes(StandardCharsets.UTF_8), ""); return keep;
            case "/api/clips": send(out, 200, "application/json", host.clips().getBytes(StandardCharsets.UTF_8), ""); return keep;
            case "/live.jpg": picture(out, args); return keep;
        }
        if (path.startsWith("/clip/") && CLIP.matcher(path.substring(6)).matches()) {
            return file(out, new File(host.clipDir(), path.substring(6)), head.get("range"), method.equals("HEAD"), args.containsKey("dl")) && keep;
        }
        text(out, 404, "not found");
        return keep;
    }

    private void picture(OutputStream out, Map<String, String> args) throws IOException, InterruptedException {
        long after = -1;
        try { after = Long.parseLong(args.getOrDefault("after", "-1")); } catch (NumberFormatException ignored) {}
        long[] id = new long[1];
        byte[] j = host.frame(after, id);
        if (j == null) text(out, 503, "no picture");
        else send(out, 200, "image/jpeg", j, "X-Frame: " + id[0] + "\r\n");
    }

    private void login(OutputStream out, String body) throws IOException {
        String given = args(body).getOrDefault("code", "").toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]", "");
        boolean ok;
        synchronized (GATE) {                       // un tentativo alla volta, e ogni errore costa un secondo e mezzo
            ok = same(given, host.code().replace("-", ""));
            if (!ok) pause(1500);
        }
        if (ok) send(out, 303, "text/plain", new byte[0], "Location: /\r\nSet-Cookie: es=" + host.session()
                + "; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict\r\n");
        else send(out, 303, "text/plain", new byte[0], "Location: /?error=1\r\n");
    }

    private boolean allowed(String cookie) {
        if (cookie == null) return false;
        for (String c : cookie.split(";")) {
            c = c.trim();
            if (c.startsWith("es=") && same(c.substring(3), host.session())) return true;
        }
        return false;
    }

    private static boolean same(String a, String b) {
        return MessageDigest.isEqual(a.getBytes(StandardCharsets.UTF_8), b.getBytes(StandardCharsets.UTF_8));
    }

    private static Map<String, String> args(String q) {
        Map<String, String> m = new HashMap<>();
        for (String s : q.split("&")) {
            int k = s.indexOf('=');
            try {
                if (k > 0) m.put(URLDecoder.decode(s.substring(0, k), "UTF-8"), URLDecoder.decode(s.substring(k + 1), "UTF-8"));
                else if (!s.isEmpty()) m.put(s, "");
            } catch (UnsupportedEncodingException | IllegalArgumentException ignored) {}
        }
        return m;
    }

    private void asset(OutputStream out, String name, String type) throws IOException {
        byte[] b = load(name);
        // l'icona per la schermata Home sta dentro la pagina: da un indirizzo http iPhone non la scarica e al suo posto mette una lettera
        if (name.endsWith(".html")) b = new String(b, StandardCharsets.UTF_8).replace("href=\"/apple-touch-icon.png\"",
                "href=\"data:image/png;base64," + Base64.getEncoder().encodeToString(load("security/icon-180.png")) + "\"").getBytes(StandardCharsets.UTF_8);
        send(out, 200, type, b, "");
    }

    private byte[] load(String name) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        try (InputStream in = host.asset(name)) {
            byte[] t = new byte[8192];
            for (int n; (n = in.read(t)) > 0; ) b.write(t, 0, n);
        }
        return b.toByteArray();
    }

    private static void text(OutputStream out, int code, String s) throws IOException {
        send(out, code, "text/plain; charset=utf-8", s.getBytes(StandardCharsets.UTF_8), "");
    }

    private static void head(OutputStream out, int code, String type, long len, String extra) throws IOException {
        out.write(("HTTP/1.1 " + code + " X\r\nContent-Type: " + type + "\r\nContent-Length: " + len
                + "\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nReferrer-Policy: no-referrer\r\n"
                + extra + "\r\n").getBytes(StandardCharsets.UTF_8));
    }

    private static void send(OutputStream out, int code, String type, byte[] b, String extra) throws IOException {
        head(out, code, type, b.length, extra);
        out.write(b);
    }

    /** Manda una clip o un'anteprima. Safari chiede i video a pezzi (Range). */
    private static boolean file(OutputStream out, File f, String range, boolean headOnly, boolean download) throws IOException {
        if (!f.isFile()) { text(out, 404, "not found"); return true; }
        long size = f.length(), a = 0, b = size - 1;
        boolean part = false;
        if (range != null && range.startsWith("bytes=") && range.indexOf(',') < 0) {
            try {
                String[] r = range.substring(6).split("-", 2);
                if (r[0].isEmpty()) a = Math.max(0, size - Long.parseLong(r[1]));
                else { a = Long.parseLong(r[0]); if (!r[1].isEmpty()) b = Math.min(b, Long.parseLong(r[1])); }
                part = true;
            } catch (RuntimeException e) { a = 0; b = size - 1; }
            if (part && (a > b || a >= size)) { send(out, 416, "text/plain", new byte[0], "Content-Range: bytes */" + size + "\r\n"); return true; }
        }
        String name = f.getName();
        head(out, part ? 206 : 200, name.endsWith(".mp4") ? "video/mp4" : "image/jpeg", b - a + 1,
                "Accept-Ranges: bytes\r\n" + (part ? "Content-Range: bytes " + a + "-" + b + "/" + size + "\r\n" : "")
                        + (download ? "Content-Disposition: attachment; filename=\"" + name + "\"\r\n" : ""));
        if (headOnly) return true;
        try (RandomAccessFile in = new RandomAccessFile(f, "r")) {
            in.seek(a);
            byte[] t = new byte[32768];
            for (long left = b - a + 1; left > 0; ) {
                int n = in.read(t, 0, (int) Math.min(t.length, left));
                if (n < 0) return false;
                out.write(t, 0, n);
                left -= n;
            }
        }
        return true;
    }
}
