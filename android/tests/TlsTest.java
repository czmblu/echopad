package io.github.czmblu.echopad;

import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;
import javax.net.ssl.*;

/** Creates the CA and a certificate, serves one https answer on the given address. Arguments: folder, address. */
public class TlsTest {
    public static void main(String[] a) throws Exception {
        Tls t = new Tls(new File(a[0]));
        Files.write(Paths.get(a[0], "ca-out.der"), t.ca());
        Files.write(Paths.get(a[0], "p.mobileconfig"), t.profile());
        InetAddress ip = InetAddress.getByName(a[1]);
        SSLServerSocket s = (SSLServerSocket) t.context(List.of(ip, InetAddress.getByName("100.64.0.1"))).getServerSocketFactory().createServerSocket(0, 5, ip);
        System.out.println("port " + s.getLocalPort() + " fp " + t.fingerprint());
        System.out.flush();
        try (Socket c = s.accept()) {
            BufferedReader r = new BufferedReader(new InputStreamReader(c.getInputStream()));
            while (!r.readLine().isEmpty()) {}
            c.getOutputStream().write("HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok".getBytes());
        }
    }
}
