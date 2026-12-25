import UIKit
import WebKit

/// Shows the page, the setup screen when there is no address, or "not answering" while it tries again.
final class MainController: UIViewController {
    private enum State { case idle, looking, page, offline }

    private var web: WKWebView!
    private var host = ""
    private var state = State.idle
    private var active = false
    private var search: Task<Void, Never>?
    private let offline = UIStackView()
    private let offlineText = Look.label(16, Look.dim)
    private let spinner = UIActivityIndicatorView(style: .large)
    private var saving: [ObjectIdentifier: URL] = [:]

    override var preferredStatusBarStyle: UIStatusBarStyle { .lightContent }
    #if !SECURITY
    override var prefersStatusBarHidden: Bool { true }
    override var prefersHomeIndicatorAutoHidden: Bool { true }
    #endif

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = Look.back
        makeWeb()
        makeOffline()
        spinner.color = Look.dim
        spinner.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(spinner)
        NSLayoutConstraint.activate([spinner.centerXAnchor.constraint(equalTo: view.centerXAnchor),
                                     spinner.centerYAnchor.constraint(equalTo: view.centerYAnchor)])
    }

    private func makeWeb() {
        let c = WKWebViewConfiguration()
        c.allowsInlineMediaPlayback = true
        c.mediaTypesRequiringUserActionForPlayback = []          // Echo's voice and the alarms, without a tap first
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? ""
        c.userContentController.addUserScript(WKUserScript(
            source: "window.EchoPadIOS={version:'\(version)',forget:function(){webkit.messageHandlers.echopad.postMessage('forget')}};",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        c.userContentController.add(Relay(self), name: "echopad")
        web = WKWebView(frame: .zero, configuration: c)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.isOpaque = false
        web.backgroundColor = Look.back
        web.scrollView.backgroundColor = Look.back
        web.scrollView.contentInsetAdjustmentBehavior = .never
        web.allowsLinkPreview = false
        web.isHidden = true
        web.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(web)
        #if SECURITY
        let g = view!                                            // the page keeps clear of the notch by itself
        NSLayoutConstraint.activate([web.leadingAnchor.constraint(equalTo: g.leadingAnchor), web.trailingAnchor.constraint(equalTo: g.trailingAnchor),
                                     web.topAnchor.constraint(equalTo: g.topAnchor), web.bottomAnchor.constraint(equalTo: g.bottomAnchor)])
        #else
        web.scrollView.bounces = false
        let g = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([web.leadingAnchor.constraint(equalTo: g.leadingAnchor), web.trailingAnchor.constraint(equalTo: g.trailingAnchor),
                                     web.topAnchor.constraint(equalTo: g.topAnchor), web.bottomAnchor.constraint(equalTo: view.bottomAnchor)])
        #endif
    }

    private func makeOffline() {
        let title = Look.label(24, bold: true)
        #if SECURITY
        title.text = T("EchoPad isn't answering", "EchoPad non risponde")
        offlineText.text = T("Check that the device with the camera is on. Away from home, also check that the VPN (such as Tailscale) is on here.",
                             "Controlla che il dispositivo con la telecamera sia acceso. Fuori casa, controlla anche che qui la VPN (per esempio Tailscale) sia accesa.")
        #else
        title.text = T("The PC isn't answering", "Il PC non risponde")
        offlineText.text = T("Check that the PC is on, that EchoPad is running, and that this device is on the same Wi-Fi.",
                             "Controlla che il PC sia acceso con EchoPad avviato e che questo dispositivo sia sullo stesso Wi-Fi.")
        #endif
        let again = Look.label(14, Look.dim)
        again.text = T("It keeps trying by itself.", "Riprova da solo.")
        for l in [title, offlineText, again] { l.textAlignment = .center }
        offline.axis = .vertical
        offline.spacing = 14
        offline.isHidden = true
        for v in [title, offlineText,
                  Look.button(T("Try now", "Riprova"), main: true) { [weak self] in self?.look() },
                  Look.button(T("Connect to another one", "Collega un altro"), main: false) { [weak self] in self?.setup() },
                  again] as [UIView] { offline.addArrangedSubview(v) }
        offline.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(offline)
        let w = offline.widthAnchor.constraint(equalToConstant: 360)
        w.priority = .defaultHigh
        NSLayoutConstraint.activate([w, offline.centerXAnchor.constraint(equalTo: view.centerXAnchor), offline.centerYAnchor.constraint(equalTo: view.centerYAnchor),
                                     offline.widthAnchor.constraint(lessThanOrEqualTo: view.safeAreaLayoutGuide.widthAnchor, constant: -40)])
    }

    // MARK: - looking for EchoPad

    func wake() {
        active = true
        #if !SECURITY
        UIApplication.shared.isIdleTimerDisabled = true          // a panel stays on
        #endif
        look()
    }

    func sleep() {
        active = false
        search?.cancel()
        search = nil
        UIApplication.shared.isIdleTimerDisabled = false
    }

    /// Finds which address answers now (at home or outside) and opens it, or keeps trying. An open page that still answers stays as it is.
    private func look() {
        guard let a = Address.saved else { setup(); return }
        search?.cancel()
        if state != .page && state != .offline { state = .looking; spinner.startAnimating() }
        search = Task { @MainActor [weak self] in
            while !Task.isCancelled {
                let r = await a.find()
                guard let self, !Task.isCancelled, self.active else { return }
                switch r {
                case .open(let h):
                    if self.state == .page {
                        let same = Address(hosts: a.hosts, code: a.code, only: self.host)
                        if h == self.host { return }
                        if case .open = await same.find() { return }
                        if Task.isCancelled { return }
                    }
                    self.open(a, h)
                    return
                case .refused:
                    self.setup(T("The code isn't valid any more: scan the QR code again.", "Il codice non vale più: inquadra di nuovo il QR."))
                    return
                case .nobody:
                    self.show(.offline)
                }
                try? await Task.sleep(nanoseconds: 4_000_000_000)
            }
        }
    }

    private func open(_ a: Address, _ h: String) {
        guard let u = a.page(h) else { return }
        host = h
        web.load(URLRequest(url: u, cachePolicy: .reloadIgnoringLocalCacheData))
    }

    private func show(_ s: State) {
        state = s
        spinner.stopAnimating()
        web.isHidden = s != .page
        offline.isHidden = s != .offline
    }

    fileprivate func setup(_ message: String = "") {
        guard presentedViewController == nil else { return }
        search?.cancel()
        spinner.stopAnimating()
        let s = SetupController(message: message, canCancel: Address.saved != nil && message.isEmpty)
        s.done = { [weak self] a in
            guard let self else { return }
            if let a, a != Address.saved {
                Address.saved = a
                self.web.loadHTMLString("", baseURL: nil)
                self.host = ""
                self.state = .idle
                self.web.isHidden = true
                self.offline.isHidden = true
            }
            self.dismiss(animated: true) { self.look() }
        }
        s.modalPresentationStyle = .fullScreen
        present(s, animated: state == .page)
    }

    private func tell(_ text: String, _ buttons: [(String, UIAlertAction.Style, () -> Void)]) {
        let a = UIAlertController(title: nil, message: text, preferredStyle: .alert)
        for (t, s, f) in buttons { a.addAction(UIAlertAction(title: t, style: s) { _ in f() }) }
        if presentedViewController == nil { present(a, animated: true) } else { buttons.first?.2() }
    }
}

extension Address {
    init(hosts: [String], code: String, only: String) { self.hosts = [only]; self.code = code }
}

/// The page's messages, without keeping the controller alive.
private final class Relay: NSObject, WKScriptMessageHandler {
    private weak var to: MainController?
    init(_ c: MainController) { to = c }
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        if m.body as? String == "forget" { to?.setup() }
    }
}

extension MainController: WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = a.request.url, let h = u.host, u.scheme == "http" || u.scheme == "https" else { decisionHandler(.allow); return }
        if a.shouldPerformDownload { decisionHandler(.download); return }
        if "\(h):\(u.port ?? 80)" == host { decisionHandler(.allow); return }
        decisionHandler(.cancel)                                 // another site: in Safari, not here
        if a.navigationType == .linkActivated { UIApplication.shared.open(u) }
    }

    func webView(_ w: WKWebView, decidePolicyFor r: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if r.isForMainFrame, let h = r.response as? HTTPURLResponse {
            if h.statusCode == 403 {
                decisionHandler(.cancel)
                setup(T("The code isn't valid any more: scan the QR code again.", "Il codice non vale più: inquadra di nuovo il QR."))
                return
            }
            if (h.value(forHTTPHeaderField: "Content-Disposition") ?? "").hasPrefix("attachment") { decisionHandler(.download); return }
        }
        decisionHandler(.allow)
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        guard !host.isEmpty else { return }
        #if SECURITY
        if w.url?.query?.contains("error") == true {
            setup(T("Wrong code: scan the QR code again.", "Codice sbagliato: inquadra di nuovo il QR."))
            return
        }
        #endif
        show(.page)
    }

    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) { failed(e) }
    func webView(_ w: WKWebView, didFail n: WKNavigation!, withError e: Error) { failed(e) }

    private func failed(_ e: Error) {
        let c = (e as NSError).code
        if c == NSURLErrorCancelled || c == 102 || host.isEmpty { return }       // 102 = turned into a download, or stopped by us
        show(.offline)
        if active { look() }
    }

    func webViewWebContentProcessDidTerminate(_ w: WKWebView) {
        state = .idle
        if active { look() }
    }

    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url, u.scheme == "https" || u.scheme == "http" { UIApplication.shared.open(u) }
        return nil
    }

    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        tell(m, [("OK", .default, completionHandler)])
    }

    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        tell(m, [(T("Cancel", "Annulla"), .cancel, { completionHandler(false) }), ("OK", .default, { completionHandler(true) })])
    }

    // "Save" on a clip: downloaded, then the share sheet (Save Video, Files, AirDrop...)
    func webView(_ w: WKWebView, navigationAction a: WKNavigationAction, didBecome d: WKDownload) { d.delegate = self }
    func webView(_ w: WKWebView, navigationResponse r: WKNavigationResponse, didBecome d: WKDownload) { d.delegate = self }

    func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename name: String, completionHandler: @escaping (URL?) -> Void) {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let f = dir.appendingPathComponent((name as NSString).lastPathComponent)
        saving[ObjectIdentifier(d)] = f
        completionHandler(f)
    }

    func downloadDidFinish(_ d: WKDownload) {
        guard let f = saving.removeValue(forKey: ObjectIdentifier(d)) else { return }
        let s = UIActivityViewController(activityItems: [f], applicationActivities: nil)
        s.completionWithItemsHandler = { _, _, _, _ in try? FileManager.default.removeItem(at: f.deletingLastPathComponent()) }
        s.popoverPresentationController?.sourceView = view
        s.popoverPresentationController?.sourceRect = CGRect(x: view.bounds.midX, y: view.bounds.maxY - 60, width: 1, height: 1)
        present(s, animated: true)
    }

    func download(_ d: WKDownload, didFailWithError e: Error, resumeData: Data?) {
        saving.removeValue(forKey: ObjectIdentifier(d))
        tell(T("It couldn't be saved. Try again.", "Non è stato salvato. Riprova."), [("OK", .default, {})])
    }
}
