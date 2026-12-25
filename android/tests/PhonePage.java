package io.github.czmblu.echopad;

import java.awt.Color;
import java.awt.Graphics2D;
import java.awt.image.BufferedImage;
import java.io.*;
import java.net.InetAddress;
import java.util.*;
import javax.imageio.ImageIO;

/** The phone page with a fake camera, only on 127.0.0.1:8781, code abcde-23456. Arguments: clip folder, seconds. */
public class PhonePage {
    public static void main(String[] a) throws Exception {
        File dir = new File(a[0]);
        Map<String, Integer> p = new TreeMap<>(Map.of("armed", 0, "locked", 0, "manual", 0, "sens", 3, "pre", 0, "rotate", -1, "alerts", 0, "pause", 5, "exit", 30));
        p.putAll(Map.of("test", 0, "mirror", 0, "upside", 0));
        String[] lang = {""}, pass = {""};
        long t0 = System.currentTimeMillis();
        Tls tls = new Tls(new File(dir, "tls"));
        Web.Host h = new Web.Host() {
            public String code() { return "abcde-23456"; }
            public String session() { return "testsession"; }
            public String view() { return "testview"; }
            /** The H.264 file given as third argument, a piece at a time, as if it came from the camera. */
            public boolean stream(OutputStream out) throws IOException, InterruptedException {
                if (a.length < 3) return false;
                int m = p.get("mirror"), u = p.get("upside");
                out.write(("HTTP/1.1 200 X\r\nContent-Type: video/h264\r\nConnection: close\r\nX-Rotate: " + u * 180 + "\r\nX-Mirror: " + m + "\r\n\r\n").getBytes());
                while (true) try (InputStream in = new FileInputStream(a[2])) {
                    byte[] b = new byte[Math.max(1, (int) (new File(a[2]).length() / 300))];            // 10 seconds at 30 fps
                    for (int n; (n = in.read(b)) > 0; Thread.sleep(33)) {
                        if (m != p.get("mirror") || u != p.get("upside")) return true;
                        out.write(b, 0, n); out.flush();
                    }
                }
            }
            public InputStream asset(String n) throws IOException { return new FileInputStream("assets/" + n); }
            public File clipDir() { return dir; }
            private boolean is(String k) { return p.get(k) == 1; }
            public String state() {
                return "{\"armed\":" + is("armed") + ",\"locked\":" + is("locked") + ",\"password\":" + !pass[0].isEmpty() + ",\"manual\":" + is("manual")
                        + ",\"exit\":" + p.get("exit") + ",\"lang\":\"" + lang[0] + "\",\"open\":true,\"recording\":" + is("manual") + ",\"wait\":0,\"sens\":" + p.get("sens")
                        + ",\"tls\":8782,\"fp\":\"test\",\"pre\":" + p.get("pre") + ",\"mirror\":" + p.get("mirror") + ",\"upside\":" + p.get("upside") + ",\"rotate\":" + p.get("rotate") + ",\"motion\":1.2,\"light\":90,\"ver\":\"0.0.0\",\"fps\":30,\"need\":1.0,\"moved\":3,\"jump\":false,\"box\":[30,35,55,70],\"pc\":0,\"model\":\"Test\",\"temp\":68,\"cpu\":14,\"ram\":280,\"video\":\"1024x768\",\"clips\":"
                        + list().length + ",\"used\":34,\"max\":1500,\"free\":2600,\"alerts\":" + p.get("alerts") + ",\"pause\":" + p.get("pause")
                        + ",\"topic\":\"ec-abcde-fghjk-mnpqr-stuvw\",\"sent\":\"" + (is("test") ? "sent" : "") + "\",\"problem\":\"\"}";
            }
            File[] list() { File[] f = dir.listFiles((d, n) -> n.endsWith(".mp4")); Arrays.sort(f, Comparator.reverseOrder()); return f; }
            public String clips() {
                StringJoiner j = new StringJoiner(",", "[", "]");
                for (File f : list()) j.add("{\"f\":\"" + f.getName() + "\",\"s\":" + f.getName().replaceAll(".*_|\\.mp4", "") + ",\"kb\":" + f.length() / 1024 + "}");
                return j.toString();
            }
            public boolean set(String k, String v) {
                if (k.equals("lang")) { lang[0] = v; return true; }
                if (!p.containsKey(k) || (pass[0].isEmpty() && (k.equals("armed") || k.equals("locked")))) return false;
                p.put(k, Integer.parseInt(v));
                if (k.equals("armed")) p.put("locked", Integer.parseInt(v));
                return true;
            }
            /** Intercom: "listen" gets a 440 Hz tone, what arrives with "talk" is measured and written to the terminal. */
            public void intercom(Ws ws) throws IOException {
                boolean[] on = {false, false};
                Thread tone = new Thread(() -> {
                    try {
                        for (long n = 0; ; Thread.sleep(20)) {
                            if (!on[0]) continue;
                            byte[] b = new byte[640];
                            for (int i = 0; i < 320; i++, n++) { short v = (short) (Math.sin(2 * Math.PI * 440 * n / 16000.0) * 8000); b[2 * i] = (byte) v; b[2 * i + 1] = (byte) (v >> 8); }
                            ws.send(Ws.BINARY, b);
                        }
                    } catch (Exception e) {}
                });
                tone.setDaemon(true); tone.start();
                long got = 0; double sum = 0;
                try {
                    for (byte[] m; (m = ws.read()) != null; ) {
                        if (ws.opcode == Ws.BINARY) {
                            if (!on[1]) continue;
                            for (int i = 0; i + 1 < m.length; i += 2) { double v = (short) ((m[i] & 0xff) | (m[i + 1] << 8)); sum += v * v; }
                            got += m.length / 2;
                            if (got % 16000 < m.length / 2) System.out.println("talk: " + got / 16000 + " s, rms " + Math.round(Math.sqrt(sum / got)));
                            continue;
                        }
                        String t = new String(m).trim();
                        System.out.println("intercom: " + t);
                        if (t.startsWith("listen ")) on[0] = t.endsWith("1");
                        if (t.startsWith("talk ")) on[1] = t.endsWith("1");
                        if (!t.equals("ping")) ws.text("state " + (on[0] ? 1 : 0) + " " + (on[1] ? 1 : 0) + " 0"); else ws.text("pong");
                    }
                } finally { tone.interrupt(); System.out.println("intercom closed, talk samples " + got); }
            }
            public byte[] profile(boolean apple) { try { return apple ? tls.profile() : tls.ca(); } catch (Exception e) { return null; } }
            public boolean password(String s) { if (!Lock.valid(s)) return false; pass[0] = s; return true; }
            public boolean delete(String f) { return Web.CLIP.matcher(f).matches() && new File(dir, f).delete(); }
            public byte[] frame(long after, long[] id) throws InterruptedException {
                long n;
                while ((n = (System.currentTimeMillis() - t0) / 100) <= after) Thread.sleep(5);
                id[0] = n;
                BufferedImage b = new BufferedImage(640, 480, BufferedImage.TYPE_INT_RGB);
                Graphics2D g = b.createGraphics();
                g.setColor(new Color(45, 52, 64)); g.fillRect(0, 0, 640, 480);
                g.setColor(new Color(200, 170, 130)); g.fillOval((int) (n * 6 % 640), 180, 90, 90);
                g.setFont(g.getFont().deriveFont(60f)); g.drawString("LEFT", 20, 80);
                g.dispose();
                if (is("mirror") || is("upside")) {
                    BufferedImage o = new BufferedImage(640, 480, BufferedImage.TYPE_INT_RGB);
                    boolean m = is("mirror") != is("upside"), u = is("upside");
                    o.createGraphics().drawImage(b, m ? 640 : 0, u ? 480 : 0, m ? -640 : 640, u ? -480 : 480, null);
                    b = o;
                }
                try { ByteArrayOutputStream o = new ByteArrayOutputStream(); ImageIO.write(b, "jpg", o); return o.toByteArray(); }
                catch (IOException e) { return null; }
            }
        };
        InetAddress lo = InetAddress.getByName(System.getProperty("bind", "127.0.0.1"));   // -Dbind=<address of the PC> to try the secure page from outside localhost
        new Web(h, lo, 8781);
        new Web(h, lo, 8782, tls.context(List.of(lo)));                 // the secure page (127.0.0.1 is outside the CA's limits: browsers will complain)
        Thread.sleep(Long.parseLong(a[1]) * 1000);
    }
}
