package io.github.czmblu.echopad;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import java.util.regex.*;
import javax.net.ssl.*;

/** Avvisi sul telefono con ntfy (12/12/2026): solo testo, mai immagini. Li manda l'Echo da solo, anche a PC spento.
 *  Il nome del canale e' casuale e fa da password. Java puro: si prova anche sul PC (prove/ProvaAvvisi.java). */
final class Alerts {
    private static final int NEED = 5;                  // movimenti di fila (a 5 al secondo: circa un secondo)
    private static final long GAP = 1500;               // piu' fermo di cosi' = si ricomincia a contare

    private final String server, topic;
    private final long[] waits;                         // attese fra un tentativo e l'altro, se manca internet
    private final ThreadPoolExecutor pool = new ThreadPoolExecutor(1, 1, 0, TimeUnit.SECONDS, new ArrayBlockingQueue<>(20),
            r -> { Thread t = new Thread(r, "avvisi"); t.setDaemon(true); return t; });
    private int run;
    private long lastMove = Long.MIN_VALUE / 2, lastAlert = Long.MIN_VALUE / 2;

    volatile String status = "";                        // com'e' andato l'ultimo, per la pagina

    Alerts(String server, String topic) { this(server, topic, new long[]{3, 10, 30, 60, 120, 300, 600, 600}); }

    Alerts(String server, String topic, long[] waitSeconds) { this.server = server; this.topic = topic; waits = waitSeconds; }

    void close() { pool.shutdownNow(); }

    /** Allarme appena inserito: il primo movimento avvisa sempre. */
    synchronized void reset() { run = 0; lastAlert = Long.MIN_VALUE / 2; }

    /** Da chiamare a ogni movimento. true = e' ora di avvisare: dura da abbastanza e non si e' appena avvisato. */
    synchronized boolean moved(long now, long pauseMs) {
        run = now - lastMove > GAP ? 1 : run + 1;
        lastMove = now;
        if (run < NEED || now - lastAlert < pauseMs) return false;
        lastAlert = now;
        return true;
    }

    /** Sempre a priorita' massima (5 su 5). click: indirizzo da aprire toccando l'avviso, o null. */
    void send(String title, String text, String tag, String click) {
        byte[] body = ("{\"topic\":" + q(topic) + ",\"title\":" + q(title) + ",\"message\":" + q(text) + ",\"priority\":5"
                + ",\"tags\":[" + q(tag) + "]" + (click == null ? "" : ",\"click\":" + q(click)) + "}").getBytes(StandardCharsets.UTF_8);
        try { pool.execute(() -> deliver(body)); } catch (RejectedExecutionException e) { status = "too many waiting"; }
    }

    private void deliver(byte[] body) {
        for (int i = 0; ; i++) {
            String why;
            try {
                int c = post(body);
                if (c == 200) { status = "sent"; return; }
                why = c == 429 ? "ntfy: too many" : "ntfy answered " + c;
                if (c >= 400 && c < 500 && c != 429 && c != 408) { status = "not sent (" + why + ")"; return; }
            } catch (SSLException e) {        // risponde un altro al posto di ntfy: di solito l'operatore lo blocca nel suo DNS
                why = "this network blocks ntfy";
            } catch (IOException e) { why = "no internet"; }
            if (i >= waits.length) { status = "not sent (" + why + ")"; return; }
            status = why + ", retrying";
            try { Thread.sleep(waits[i] * 1000); } catch (InterruptedException e) { return; }
        }
    }

    /** Alcuni operatori nel loro DNS mandano ntfy a una pagina di blocco, che non ha il suo certificato.
     *  Solo in quel caso si chiede l'indirizzo vero a Cloudflare; il certificato di ntfy si controlla comunque. */
    private int post(byte[] body) throws IOException {
        try { return direct(body); }
        catch (SSLException | UnknownHostException e) {
            URL u = new URL(server);
            if (!u.getProtocol().equals("https")) throw e;
            List<String> ips;
            try { ips = lookup(u.getHost()); } catch (IOException no) { throw e; }
            for (String ip : ips) try { return to(ip, u, body); } catch (IOException next) { /* il prossimo indirizzo */ }
            throw e;
        }
    }

    /** Gli indirizzi IPv4 di un nome, chiesti a 1.1.1.1 via HTTPS. */
    private static List<String> lookup(String host) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL("https://1.1.1.1/dns-query?type=A&name=" + host).openConnection();
        try {
            c.setConnectTimeout(10_000); c.setReadTimeout(10_000);
            c.setRequestProperty("Accept", "application/dns-json");
            c.setRequestProperty("User-Agent", "EchoPad");
            if (c.getResponseCode() != 200) throw new IOException("dns " + c.getResponseCode());
            StringBuilder b = new StringBuilder();
            try (Reader in = new InputStreamReader(c.getInputStream(), StandardCharsets.UTF_8)) {
                for (int k; b.length() < 20_000 && (k = in.read()) >= 0; ) b.append((char) k);
            }
            List<String> l = new ArrayList<>();
            Matcher m = Pattern.compile("\"data\":\"(\\d{1,3}(?:\\.\\d{1,3}){3})\"").matcher(b);
            while (m.find()) l.add(m.group(1));
            return l;
        } finally { c.disconnect(); }
    }

    /** La stessa richiesta a un indirizzo preciso, col certificato controllato sul nome vero. */
    private static int to(String ip, URL u, byte[] body) throws IOException {
        int port = u.getPort() < 0 ? 443 : u.getPort();
        try (Socket plain = new Socket()) {
            plain.connect(new InetSocketAddress(ip, port), 10_000);
            plain.setSoTimeout(15_000);
            try (SSLSocket s = (SSLSocket) ((SSLSocketFactory) SSLSocketFactory.getDefault()).createSocket(plain, u.getHost(), port, true)) {
                SSLParameters p = s.getSSLParameters();
                p.setEndpointIdentificationAlgorithm("HTTPS");
                s.setSSLParameters(p);
                s.startHandshake();
                OutputStream o = s.getOutputStream();
                o.write(("POST / HTTP/1.1\r\nHost: " + u.getHost() + "\r\nUser-Agent: EchoPad\r\nContent-Type: application/json\r\nContent-Length: "
                        + body.length + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
                o.write(body); o.flush();
                String l = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.US_ASCII)).readLine();
                if (l == null || !l.matches("HTTP/1\\.[01] \\d{3}.*")) throw new IOException("answer");
                return Integer.parseInt(l.substring(9, 12));
            }
        }
    }

    private int direct(byte[] body) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(server).openConnection();
        try {
            c.setConnectTimeout(10_000); c.setReadTimeout(15_000);
            c.setInstanceFollowRedirects(false);
            c.setRequestMethod("POST"); c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            c.setRequestProperty("User-Agent", "EchoPad");
            c.setFixedLengthStreamingMode(body.length);
            try (OutputStream o = c.getOutputStream()) { o.write(body); }
            return c.getResponseCode();
        } finally { c.disconnect(); }
    }

    private static String q(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (char c : s.toCharArray()) {
            if (c == '"' || c == '\\') b.append('\\').append(c);
            else if (c < 32) b.append(' ');
            else b.append(c);
        }
        return b.append('"').toString();
    }
}
