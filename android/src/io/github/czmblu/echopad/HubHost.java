package io.github.czmblu.echopad;

import android.content.*;
import android.content.pm.PackageManager;
import java.io.*;
import java.net.*;
import java.util.*;

/** Keeps the Hub running on a device where EchoPad is the home screen (a wall panel that is always on), never on a phone. */
final class HubHost implements Hub.Host {
    private static Hub hub;
    private final Context c;

    private HubHost(Context c) { this.c = c; }

    static synchronized void start(Context any) {
        Context c = any.getApplicationContext();
        boolean home = c.getPackageManager().getComponentEnabledSetting(new ComponentName(c, c.getPackageName() + ".Home")) == PackageManager.COMPONENT_ENABLED_STATE_ENABLED;
        if (!home) { if (hub != null) { hub.close(); hub = null; } return; }
        if (hub != null) return;
        try { hub = new Hub(new HubHost(c), null, Hub.PORT); } catch (IOException ignored) {}          // port taken: tried again at the next onResume
    }

    @Override public String pc() { return c.getSharedPreferences("echopad", Context.MODE_PRIVATE).getString("url", ""); }
    @Override public File dir() { return new File(c.getFilesDir(), "hub"); }

    @Override public List<String> addresses() {
        List<String> l = new ArrayList<>();
        try {
            for (NetworkInterface i : Collections.list(NetworkInterface.getNetworkInterfaces()))
                for (InetAddress a : Collections.list(i.getInetAddresses()))
                    if (a instanceof Inet4Address && !a.isLoopbackAddress() && !a.isLinkLocalAddress()) l.add(a.getHostAddress());
        } catch (SocketException ignored) {}
        return l;
    }

    @Override public String security() {
        SecurityService s = SecurityService.self;
        return s == null ? "{\"on\":false}" : "{\"on\":true,\"armed\":" + s.armed() + ",\"locked\":" + s.locked() + "}";
    }

    /** From the Wi-Fi address, so that an always-on VPN doesn't swallow it. */
    @Override public void wake(byte[] packet, String broadcast) throws IOException {
        IOException last = null;
        boolean sent = false;
        for (String me : addresses()) {
            if (Hub.vpn(me)) continue;
            try (DatagramSocket d = new DatagramSocket(new InetSocketAddress(me, 0))) {
                d.setBroadcast(true);
                for (String to : new LinkedHashSet<>(Arrays.asList(broadcast, "255.255.255.255")))
                    for (int port : new int[]{9, 7}) try { d.send(new DatagramPacket(packet, packet.length, InetAddress.getByName(to), port)); sent = true; } catch (IOException e) { last = e; }
            } catch (IOException e) { last = e; }
        }
        if (!sent && last != null) throw last;
    }
}
