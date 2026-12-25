package io.github.czmblu.echopad;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Base64;

/** WebSocket minimo (RFC 6455) per l'audio del citofono, 18/12/2026. Java puro: si prova anche sul PC. */
final class Ws {
    static final int TEXT = 1, BINARY = 2, CLOSE = 8, PING = 9, PONG = 10;
    private final InputStream in;
    private final OutputStream out;
    int opcode;                                   // dell'ultimo messaggio letto

    Ws(InputStream in, OutputStream out) { this.in = in; this.out = out; }

    static String accept(String key) {
        try {
            MessageDigest d = MessageDigest.getInstance("SHA-1");
            return Base64.getEncoder().encodeToString(d.digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").getBytes(StandardCharsets.US_ASCII)));
        } catch (NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }

    /** Un messaggio intero (i ping hanno gia' la risposta); null quando il collegamento e' chiuso. Al massimo 64 KB. */
    byte[] read() throws IOException {
        ByteArrayOutputStream msg = new ByteArrayOutputStream();
        int first = 0;
        while (true) {
            int b0 = in.read(), b1 = in.read();
            if (b0 < 0 || b1 < 0) return null;
            int op = b0 & 0x0f;
            long len = b1 & 0x7f;
            if (len == 126) len = (in.read() << 8) | in.read();
            else if (len == 127) { len = 0; for (int i = 0; i < 8; i++) len = (len << 8) | in.read(); }
            if (len < 0 || len > 65536) return null;
            byte[] mask = new byte[4];
            boolean masked = (b1 & 0x80) != 0;
            if (masked) full(mask);
            byte[] p = new byte[(int) len];
            full(p);
            if (masked) for (int i = 0; i < p.length; i++) p[i] ^= mask[i & 3];
            if (op == PING) { send(PONG, p); continue; }
            if (op == PONG) continue;
            if (op == CLOSE) { try { send(CLOSE, new byte[0]); } catch (IOException ignored) {} return null; }
            if (op != 0) first = op;
            msg.write(p, 0, p.length);
            if (msg.size() > 65536) return null;
            if ((b0 & 0x80) != 0) { opcode = first; return msg.toByteArray(); }
        }
    }

    private void full(byte[] b) throws IOException {
        for (int n = 0; n < b.length; ) { int r = in.read(b, n, b.length - n); if (r < 0) throw new EOFException(); n += r; }
    }

    /** Un messaggio dal server (senza maschera). */
    synchronized void send(int op, byte[] p) throws IOException {
        int n = p.length;
        out.write(0x80 | op);
        if (n < 126) out.write(n);
        else if (n < 65536) { out.write(126); out.write(n >> 8); out.write(n); }
        else { out.write(127); for (int i = 7; i >= 0; i--) out.write((int) ((long) n >> (8 * i))); }
        out.write(p);
        out.flush();
    }

    void text(String s) throws IOException { send(TEXT, s.getBytes(StandardCharsets.UTF_8)); }
}
