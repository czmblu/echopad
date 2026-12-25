package io.github.czmblu.echopad;

import java.io.*;
import java.net.InetAddress;
import java.nio.file.*;
import java.util.*;

/** Control's server with a made-up device, on 127.0.0.1. No arguments: quick checks. Arguments: folder, port, seconds; the PC's address is read from folder/pc. */
public class HubTest {
    static final List<String> sent = Collections.synchronizedList(new ArrayList<>());

    static Hub.Host host(Path dir) {
        return new Hub.Host() {
            public String pc() { try { return Files.readString(dir.resolve("pc")).trim(); } catch (IOException e) { return ""; } }
            public File dir() { return dir.resolve("hub").toFile(); }
            public List<String> addresses() { return List.of("192.0.2.50", "100.64.1.2"); }
            public String security() { return "{\"on\":true,\"armed\":false,\"locked\":false}"; }
            public void wake(byte[] p, String to) throws IOException {
                StringBuilder s = new StringBuilder(to).append(' ').append(p.length).append(' ');
                for (int i = 0; i < 12; i++) s.append(String.format("%02x", p[i]));
                sent.add(s.toString());
                Files.writeString(dir.resolve("wake.log"), s + "\n", StandardOpenOption.CREATE, StandardOpenOption.APPEND);
            }
        };
    }

    static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); System.out.println("ok  " + what); }

    public static void main(String[] a) throws Exception {
        if (a.length > 0) {
            Hub h = new Hub(host(Path.of(a[0])), InetAddress.getByName("127.0.0.1"), Integer.parseInt(a[1]));
            Thread.sleep(Long.parseLong(a[2]) * 1000);
            h.close();
            return;
        }
        byte[] m = Hub.magic("02:00:5e:10:20:ff");
        check(m != null && m.length == 102 && m[5] == -1 && m[6] == 2 && m[101] == -1 && m[96] == 2, "wake packet");
        check(Hub.magic("nonsense") == null && Hub.magic("") == null, "no wake packet without a card address");
        check(Hub.vpn("100.64.0.1") && Hub.vpn("100.127.1.1") && !Hub.vpn("100.128.0.1") && !Hub.vpn("192.168.1.2"), "VPN addresses");
    }
}
