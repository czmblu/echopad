package io.github.czmblu.echopad;

import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;

/** The password of the Security tab (12/12/2026). Only a salted hash is kept, on this device. Plain Java. */
final class Lock {
    static final int MIN = 4, MAX = 10;
    private static final int ROUNDS = 30_000, FREE = 5;

    private int fails;
    private long until;

    static boolean valid(String p) { return p != null && p.matches("\\d{" + MIN + "," + MAX + "}"); }

    static String make(String p) {
        byte[] salt = new byte[16];
        new SecureRandom().nextBytes(salt);
        return ROUNDS + ":" + hex(salt) + ":" + hex(hash(p, salt, ROUNDS));
    }

    static boolean matches(String stored, String p) {
        String[] s = stored.split(":");
        if (s.length != 3 || p.isEmpty()) return false;
        return MessageDigest.isEqual(hash(p, unhex(s[1]), Integer.parseInt(s[0])), unhex(s[2]));
    }

    /** Seconds to wait before another try, 0 = go on. */
    synchronized int pause(long now) { return (int) Math.max(0, (until - now + 999) / 1000); }

    synchronized int fails() { return fails; }

    /** After 5 wrong tries: 30 s, then 1, 2, 4, 8 minutes, at most 10. */
    synchronized boolean check(String stored, String p, long now) {
        if (now < until) return false;
        if (matches(stored, p)) { fails = 0; until = 0; return true; }
        fails++;
        if (fails >= FREE) until = now + Math.min(600_000L, 30_000L << Math.min(10, fails - FREE));
        return false;
    }

    private static byte[] hash(String p, byte[] salt, int rounds) {
        try {
            return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
                    .generateSecret(new PBEKeySpec(p.toCharArray(), salt, rounds, 256)).getEncoded();
        } catch (GeneralSecurityException e) { throw new IllegalStateException(e); }
    }

    private static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format("%02x", x));
        return s.toString();
    }

    private static byte[] unhex(String s) {
        byte[] b = new byte[s.length() / 2];
        for (int i = 0; i < b.length; i++) b[i] = (byte) Integer.parseInt(s.substring(2 * i, 2 * i + 2), 16);
        return b;
    }
}
