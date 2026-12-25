package io.github.czmblu.echopad;

import java.io.*;
import java.math.BigInteger;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.*;
import java.security.spec.*;
import java.text.SimpleDateFormat;
import java.util.*;
import javax.net.ssl.*;

/**
 * La pagina sicura (https) della scheda Security, 18/12/2026: sull'iPhone il browser da' il microfono (per parlare
 * attraverso l'Echo) solo a pagine sicure. Il dispositivo crea una sua piccola autorita' (CA) e con quella un
 * certificato per i suoi indirizzi; sul telefono si installa una volta la CA.
 *
 * La CA vale SOLO per indirizzi IP privati e di Tailscale e per nessun nome di sito (Name Constraints): anche se
 * qualcuno rubasse la sua chiave, non potrebbe fingersi un altro sito sul telefono.
 * Java puro (niente Android): si prova anche sul PC (tests/TlsTest.java).
 */
final class Tls {
    static final String NAME = "EchoPad Security";
    private final File dir;
    private KeyPair caKey;
    private byte[] caDer;

    Tls(File dir) { this.dir = dir; }

    /** La CA, creata la prima volta e poi sempre quella (cosi' il telefono non va riconfigurato). */
    synchronized byte[] ca() throws GeneralSecurityException, IOException {
        if (caDer != null) return caDer;
        File k = new File(dir, "ca.key"), c = new File(dir, "ca.der");
        if (k.isFile() && c.isFile()) {
            caKey = new KeyPair(certOf(read(c)).getPublicKey(),
                    KeyFactory.getInstance("EC").generatePrivate(new PKCS8EncodedKeySpec(read(k))));
            return caDer = read(c);
        }
        dir.mkdirs();
        caKey = newKey();
        byte[] name = name(NAME + " " + hex(rand(3)));
        byte[] der = sign(caKey, tbs(name, name, caKey.getPublic(), 3650, seq(
                ext("2.5.29.19", true, seq(bool(true))),                                     // e' una CA
                ext("2.5.29.15", true, bits(0x06)),                                          // firma certificati
                ext("2.5.29.14", false, oct(keyId(caKey.getPublic()))),
                ext("2.5.29.30", true, constraints()))));
        write(k, caKey.getPrivate().getEncoded());
        write(c, der);
        return caDer = der;
    }

    /** SSLContext con un certificato per questi indirizzi, firmato dalla CA; valido 397 giorni (limite di iPhone 825). */
    synchronized SSLContext context(List<InetAddress> ips) throws GeneralSecurityException, IOException {
        byte[] ca = ca();
        KeyPair leaf = newKey();
        List<byte[]> alt = new ArrayList<>();
        for (InetAddress a : ips) alt.add(tag(0x87, a.getAddress()));                     // iPAddress
        byte[] der = sign(caKey, tbs(certName(ca), seq(),
                leaf.getPublic(), 397, seq(
                ext("2.5.29.19", true, seq()),
                ext("2.5.29.15", true, bits(0x80)),                                          // firma digitale
                ext("2.5.29.37", false, seq(oid("1.3.6.1.5.5.7.3.1"))),                      // server
                ext("2.5.29.17", true, seq(alt.toArray(new byte[0][]))),   // senza nome: conta solo l'indirizzo
                ext("2.5.29.35", false, seq(tag(0x80, keyId(caKey.getPublic())))))));
        KeyStore ks = KeyStore.getInstance(KeyStore.getDefaultType());
        ks.load(null, null);
        char[] pw = "x".toCharArray();
        ks.setKeyEntry("leaf", leaf.getPrivate(), pw, new java.security.cert.Certificate[]{certOf(der), certOf(ca)});
        KeyManagerFactory kmf = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
        kmf.init(ks, pw);
        SSLContext ctx = SSLContext.getInstance("TLS");
        ctx.init(kmf.getKeyManagers(), null, null);
        return ctx;
    }

    /** Profilo per iPhone/iPad (.mobileconfig) con dentro la CA. */
    byte[] profile() throws GeneralSecurityException, IOException {
        String b64 = Base64.getEncoder().encodeToString(ca());
        String id = hex(MessageDigest.getInstance("SHA-256").digest(ca())).substring(0, 32).toUpperCase(Locale.ROOT);
        String uuid = id.substring(0, 8) + "-" + id.substring(8, 12) + "-" + id.substring(12, 16) + "-" + id.substring(16, 20) + "-" + id.substring(20, 32);
        String uuid2 = new StringBuilder(uuid).reverse().toString();
        return ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n"
                + "<plist version=\"1.0\"><dict>\n<key>PayloadContent</key><array><dict>\n"
                + "<key>PayloadCertificateFileName</key><string>echopad-security.cer</string>\n"
                + "<key>PayloadContent</key><data>" + b64 + "</data>\n"
                + "<key>PayloadDisplayName</key><string>" + NAME + "</string>\n"
                + "<key>PayloadIdentifier</key><string>io.github.czmblu.echopad.security.ca." + id + "</string>\n"
                + "<key>PayloadType</key><string>com.apple.security.root</string>\n"
                + "<key>PayloadUUID</key><string>" + uuid2 + "</string>\n<key>PayloadVersion</key><integer>1</integer>\n</dict></array>\n"
                + "<key>PayloadDescription</key><string>Secure page of the EchoPad Security tab, for talking through the device. Valid only for private and Tailscale IP addresses.</string>\n"
                + "<key>PayloadDisplayName</key><string>" + NAME + "</string>\n"
                + "<key>PayloadIdentifier</key><string>io.github.czmblu.echopad.security." + id + "</string>\n"
                + "<key>PayloadType</key><string>Configuration</string>\n"
                + "<key>PayloadUUID</key><string>" + uuid + "</string>\n<key>PayloadVersion</key><integer>1</integer>\n"
                + "</dict></plist>\n").getBytes(StandardCharsets.UTF_8);
    }

    /** Impronta SHA-256 della CA, da confrontare sul telefono. */
    String fingerprint() throws GeneralSecurityException, IOException {
        String h = hex(MessageDigest.getInstance("SHA-256").digest(ca())).toUpperCase(Locale.ROOT);
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < 16; i += 2) b.append(i > 0 ? ":" : "").append(h, i, i + 2);
        return b.toString();
    }

    // ---------------------------------------------------------------- certificati (DER scritto a mano)

    /** Solo IP privati (10/8, 172.16/12, 192.168/16) e Tailscale (100.64/10); nomi di sito: solo ".invalid", cioe' nessuno. */
    private static byte[] constraints() {
        int[][] nets = {{10, 0, 0, 0, 255, 0, 0, 0}, {172, 16, 0, 0, 255, 240, 0, 0}, {192, 168, 0, 0, 255, 255, 0, 0},
                {100, 64, 0, 0, 255, 192, 0, 0}};
        List<byte[]> t = new ArrayList<>();
        t.add(seq(tag(0x82, "invalid".getBytes(StandardCharsets.US_ASCII))));
        for (int[] n : nets) { byte[] b = new byte[8]; for (int i = 0; i < 8; i++) b[i] = (byte) n[i]; t.add(seq(tag(0x87, b))); }
        return seq(tag(0xA0, cat(t.toArray(new byte[0][]))));
    }

    private static KeyPair newKey() throws GeneralSecurityException {
        KeyPairGenerator g = KeyPairGenerator.getInstance("EC");
        g.initialize(new ECGenParameterSpec("secp256r1"));
        return g.generateKeyPair();
    }

    private static byte[] tbs(byte[] issuer, byte[] subject, PublicKey key, int days, byte[] exts) {
        long now = System.currentTimeMillis();
        byte[] serial = rand(15); serial[0] &= 0x7f; serial[0] |= 0x10;
        return seq(tag(0xA0, integer(BigInteger.valueOf(2))), tag(0x02, serial), seq(oid("1.2.840.10045.4.3.2")), issuer,
                seq(time(now - 86_400_000L), time(now + days * 86_400_000L)), subject, key.getEncoded(), tag(0xA3, exts));
    }

    private static byte[] sign(KeyPair k, byte[] tbs) throws GeneralSecurityException {
        Signature s = Signature.getInstance("SHA256withECDSA");
        s.initSign(k.getPrivate());
        s.update(tbs);
        return seq(tbs, seq(oid("1.2.840.10045.4.3.2")), bits0(s.sign()));
    }

    private static X509Certificate certOf(byte[] der) throws CertificateException {
        return (X509Certificate) CertificateFactory.getInstance("X.509").generateCertificate(new ByteArrayInputStream(der));
    }

    private static byte[] certName(byte[] der) throws CertificateException {
        return certOf(der).getSubjectX500Principal().getEncoded();
    }

    private static byte[] keyId(PublicKey k) throws GeneralSecurityException {
        return Arrays.copyOf(MessageDigest.getInstance("SHA-1").digest(k.getEncoded()), 20);
    }

    private static byte[] name(String cn) {
        return seq(tag(0x31, seq(oid("2.5.4.3"), tag(0x0C, cn.getBytes(StandardCharsets.UTF_8)))));
    }

    private static byte[] ext(String id, boolean critical, byte[] value) {
        return critical ? seq(oid(id), bool(true), oct(value)) : seq(oid(id), oct(value));
    }

    private static byte[] time(long ms) {
        SimpleDateFormat f = new SimpleDateFormat(ms < 2524608000000L ? "yyMMddHHmmss'Z'" : "yyyyMMddHHmmss'Z'", Locale.ROOT);
        f.setTimeZone(TimeZone.getTimeZone("UTC"));
        return tag(ms < 2524608000000L ? 0x17 : 0x18, f.format(new Date(ms)).getBytes(StandardCharsets.US_ASCII));
    }

    private static byte[] oid(String s) {
        String[] p = s.split("\\.");
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        b.write(Integer.parseInt(p[0]) * 40 + Integer.parseInt(p[1]));
        for (int i = 2; i < p.length; i++) {
            long v = Long.parseLong(p[i]);
            byte[] t = new byte[10]; int n = 0;
            do { t[n++] = (byte) (v & 0x7f); v >>= 7; } while (v > 0);
            for (int j = n - 1; j >= 0; j--) b.write(t[j] | (j > 0 ? 0x80 : 0));
        }
        return tag(0x06, b.toByteArray());
    }

    private static byte[] integer(BigInteger v) { return tag(0x02, v.toByteArray()); }
    private static byte[] bool(boolean v) { return tag(0x01, new byte[]{(byte) (v ? 0xff : 0)}); }
    private static byte[] oct(byte[] v) { return tag(0x04, v); }
    private static byte[] bits0(byte[] v) { return tag(0x03, cat(new byte[]{0}, v)); }
    /** KeyUsage: un byte di bit, con il numero di bit finali non usati. */
    private static byte[] bits(int b) { return tag(0x03, new byte[]{(byte) Integer.numberOfTrailingZeros(b), (byte) b}); }
    private static byte[] seq(byte[]... parts) { return tag(0x30, cat(parts)); }

    private static byte[] tag(int t, byte[] v) {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        b.write(t);
        int n = v.length;
        if (n < 128) b.write(n);
        else if (n < 256) { b.write(0x81); b.write(n); }
        else if (n < 65536) { b.write(0x82); b.write(n >> 8); b.write(n); }
        else { b.write(0x83); b.write(n >> 16); b.write(n >> 8); b.write(n); }
        b.write(v, 0, n);
        return b.toByteArray();
    }

    private static byte[] cat(byte[]... parts) {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        for (byte[] p : parts) b.write(p, 0, p.length);
        return b.toByteArray();
    }

    private static byte[] rand(int n) { byte[] b = new byte[n]; new SecureRandom().nextBytes(b); return b; }

    private static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format("%02x", x));
        return s.toString();
    }

    private static byte[] read(File f) throws IOException {
        try (InputStream in = new FileInputStream(f)) {
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            byte[] t = new byte[4096];
            for (int n; (n = in.read(t)) > 0; ) b.write(t, 0, n);
            return b.toByteArray();
        }
    }

    private static void write(File f, byte[] b) throws IOException {
        File t = new File(f.getPath() + ".tmp");
        try (OutputStream o = new FileOutputStream(t)) { o.write(b); }
        if (!t.renameTo(f)) throw new IOException("cannot save " + f);
    }
}
