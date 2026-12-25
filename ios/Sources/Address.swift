import Foundation

/// Where to connect. Saved on the phone only.
/// EchoPad: the address in the QR code, http://IP:8765/?k=CODE.
/// EchoPad Security: the QR code of the Security tab, http://IP:8780/#c=CODE&a=OTHER:8780 (at home and through a VPN).
struct Address: Equatable {
    var hosts: [String]          // "192.0.2.1:8765", the first one is preferred
    var code: String

    #if SECURITY
    static let port = 8780
    #else
    static let port = 8765
    #endif

    /// From a QR code or from what was typed. nil = it isn't an address of this app.
    init?(_ text: String, code typed: String = "") {
        var s = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty else { return nil }
        if !s.contains("://") { s = "http://" + s }
        guard let u = URLComponents(string: s), u.scheme == "http", let host = u.host, !host.isEmpty else { return nil }
        #if SECURITY
        var frag = URLComponents()
        frag.percentEncodedQuery = u.percentEncodedFragment
        let items = frag.queryItems ?? []
        let found = items.first { $0.name == "c" }?.value ?? typed
        let more = (items.first { $0.name == "a" }?.value ?? "").split(separator: ",").map(String.init)
        guard u.port ?? Address.port != 8765 else { return nil }       // the QR code of the panel, not this one
        #else
        let found = u.queryItems?.first { $0.name == "k" }?.value ?? typed
        let more: [String] = []
        #endif
        code = found.trimmingCharacters(in: .whitespacesAndNewlines)
        guard code.range(of: "^[A-Za-z0-9_-]{4,200}$", options: .regularExpression) != nil else { return nil }
        hosts = ["\(host):\(u.port ?? Address.port)"]
        for m in more where m.range(of: "^[A-Za-z0-9.-]+(:[0-9]+)?$", options: .regularExpression) != nil {
            hosts.append(m.contains(":") ? m : "\(m):\(Address.port)")
        }
    }

    func page(_ host: String) -> URL? {
        #if SECURITY
        return URL(string: "http://\(host)/#c=\(code)")
        #else
        return URL(string: "http://\(host)/?k=\(code)")
        #endif
    }

    /// Text that gives the same address back (it is what gets saved).
    var text: String {
        let first = page(hosts[0])?.absoluteString ?? ""
        return hosts.count > 1 ? first + "&a=" + hosts.dropFirst().joined(separator: ",") : first
    }

    private static let key = "address"
    static var saved: Address? {
        get { UserDefaults.standard.string(forKey: key).flatMap { Address($0) } }
        set { UserDefaults.standard.set(newValue?.text, forKey: key) }
    }

    enum Answer { case open(String), refused, nobody }

    /// Asks every address at once and takes the first that answers like an EchoPad.
    func find() async -> Answer {
        await withTaskGroup(of: Answer.self) { group in
            for h in hosts { group.addTask { await Address.ask(h, code) } }
            var refused = false
            for await a in group {
                if case .open = a { group.cancelAll(); return a }
                if case .refused = a { refused = true }
            }
            return refused ? .refused : .nobody
        }
    }

    private static let net: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 5
        c.timeoutIntervalForResource = 8
        c.waitsForConnectivity = false
        return URLSession(configuration: c)
    }()

    private static func ask(_ host: String, _ code: String) async -> Answer {
        #if SECURITY
        // without the code: it only goes to a page that says it is EchoPad Security
        guard let u = URL(string: "http://\(host)/"), let (d, r) = try? await net.data(from: u) else { return .nobody }
        let mine = String(decoding: d, as: UTF8.self).contains("<title>EchoPad Security</title>")
        return (r as? HTTPURLResponse)?.statusCode == 200 && mine ? .open(host) : .nobody
        #else
        guard let u = URL(string: "http://\(host)/?k=\(code)"), let (_, r) = try? await net.data(from: u) else { return .nobody }
        let s = (r as? HTTPURLResponse)?.statusCode ?? 0
        return s == 200 ? .open(host) : s == 403 ? .refused : .nobody
        #endif
    }
}
