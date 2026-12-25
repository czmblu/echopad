import AVFoundation
import UIKit

/// First time: scan the QR code, or type the address.
final class SetupController: UIViewController, UITextFieldDelegate {
    var done: ((Address?) -> Void)?

    private let message: String, canCancel: Bool
    private let error = Look.label(15, UIColor(red: 1, green: 180 / 255, blue: 171 / 255, alpha: 1))
    private let address = UITextField(), code = UITextField()
    private let scroll = UIScrollView()

    init(message: String, canCancel: Bool) {
        self.message = message; self.canCancel = canCancel
        super.init(nibName: nil, bundle: nil)
    }
    required init?(coder: NSCoder) { nil }
    override var preferredStatusBarStyle: UIStatusBarStyle { .lightContent }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = Look.back
        let title = Look.label(30, bold: true), text = Look.label(17, Look.dim), or = Look.label(15, Look.dim)
        #if SECURITY
        title.text = "EchoPad Security"
        text.text = T("On the device with the camera open EchoPad's Security tab, tap QR code, and scan it.",
                      "Sul dispositivo con la telecamera apri la scheda Security di EchoPad, tocca QR code e inquadralo.")
        or.text = T("Or type the address and the code you see there:", "Oppure scrivi l'indirizzo e il codice che vedi lì:")
        field(address, "192.168.1.20:8780")
        field(code, T("code", "codice"))
        #else
        title.text = "EchoPad"
        text.text = T("On the PC open EchoPad Control and tap Connect a device, or Settings → Connect on another panel, then scan the QR code.",
                      "Sul PC apri EchoPad Control e scegli Connect a device, oppure Settings → Connect su un altro pannello, poi inquadra il QR.")
        or.text = T("Or type the address under the QR code:", "Oppure scrivi l'indirizzo che c'è sotto il QR:")
        field(address, "http://192.168.1.10:8765/?k=…")
        #endif
        error.text = message
        let col = UIStackView(arrangedSubviews: [title, text])
        col.axis = .vertical
        col.spacing = 14
        if AVCaptureDevice.default(for: .video) != nil {
            col.addArrangedSubview(Look.button(T("Scan the QR code", "Inquadra il QR"), main: true) { [weak self] in self?.scan() })
        }
        col.addArrangedSubview(or)
        col.addArrangedSubview(address)
        #if SECURITY
        col.addArrangedSubview(code)
        #endif
        col.addArrangedSubview(Look.button(T("Connect", "Collega"), main: false) { [weak self] in self?.typed() })
        col.addArrangedSubview(error)
        if canCancel { col.addArrangedSubview(Look.button(T("Cancel", "Annulla"), main: false) { [weak self] in self?.done?(nil) }) }
        col.setCustomSpacing(26, after: text)
        scroll.keyboardDismissMode = .interactive
        scroll.translatesAutoresizingMaskIntoConstraints = false
        col.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(scroll)
        scroll.addSubview(col)
        let w = col.widthAnchor.constraint(equalToConstant: 420)
        w.priority = .defaultHigh
        NSLayoutConstraint.activate([
            scroll.leadingAnchor.constraint(equalTo: view.leadingAnchor), scroll.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            scroll.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            scroll.bottomAnchor.constraint(equalTo: view.keyboardLayoutGuide.topAnchor),
            w, col.widthAnchor.constraint(lessThanOrEqualTo: view.safeAreaLayoutGuide.widthAnchor, constant: -44),
            col.centerXAnchor.constraint(equalTo: scroll.frameLayoutGuide.centerXAnchor),
            col.topAnchor.constraint(equalTo: scroll.contentLayoutGuide.topAnchor, constant: 44),
            col.bottomAnchor.constraint(equalTo: scroll.contentLayoutGuide.bottomAnchor, constant: -24)])
    }

    private func field(_ f: UITextField, _ hint: String) {
        f.attributedPlaceholder = NSAttributedString(string: hint, attributes: [.foregroundColor: Look.dim.withAlphaComponent(0.6)])
        f.accessibilityLabel = hint
        f.backgroundColor = Look.card
        f.textColor = .white
        f.font = .monospacedSystemFont(ofSize: 16, weight: .regular)
        f.layer.cornerRadius = 12
        f.leftView = UIView(frame: CGRect(x: 0, y: 0, width: 14, height: 1))
        f.leftViewMode = .always
        f.heightAnchor.constraint(equalToConstant: 50).isActive = true
        f.autocapitalizationType = .none
        f.autocorrectionType = .no
        f.spellCheckingType = .no
        f.keyboardType = .URL
        f.returnKeyType = .go
        f.clearButtonMode = .whileEditing
        f.delegate = self
    }

    func textFieldShouldReturn(_ f: UITextField) -> Bool { typed(); return true }

    private func typed() {
        if let a = Address(address.text ?? "", code: code.text ?? "") { view.endEditing(true); done?(a); return }
        #if SECURITY
        error.text = T("Write both the address and the code, as you see them in the Security tab.", "Scrivi sia l'indirizzo sia il codice, come li vedi nella scheda Security.")
        #else
        error.text = T("Write the whole address, up to the end of the code after k=.", "Scrivi tutto l'indirizzo, fino alla fine del codice dopo k=.")
        #endif
    }

    private func scan() {
        AVCaptureDevice.requestAccess(for: .video) { ok in
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                if !ok {
                    self.error.text = T("Allow the camera in Settings → Privacy → Camera, or type the address.", "Consenti la fotocamera in Impostazioni → Privacy → Fotocamera, o scrivi l'indirizzo.")
                    return
                }
                let s = ScanController()
                s.found = { [weak self] a in self?.dismiss(animated: true) { self?.done?(a) } }
                self.present(s, animated: true)
            }
        }
    }
}

/// The camera, until it sees a QR code of this app.
final class ScanController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
    var found: ((Address) -> Void)?

    private let session = AVCaptureSession()
    private let queue = DispatchQueue(label: "scan")
    private var layer: AVCaptureVideoPreviewLayer?
    private let text = Look.label(17, .white, bold: true)
    private var finished = false

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        if let d = AVCaptureDevice.default(for: .video), let i = try? AVCaptureDeviceInput(device: d), session.canAddInput(i) {
            session.addInput(i)
            let o = AVCaptureMetadataOutput()
            if session.canAddOutput(o) {
                session.addOutput(o)
                o.setMetadataObjectsDelegate(self, queue: .main)
                if o.availableMetadataObjectTypes.contains(.qr) { o.metadataObjectTypes = [.qr] }
            }
        }
        let l = AVCaptureVideoPreviewLayer(session: session)
        l.videoGravity = .resizeAspectFill
        view.layer.addSublayer(l)
        layer = l
        text.text = T("Point the camera at the QR code", "Inquadra il QR")
        text.textAlignment = .center
        let close = Look.button(T("Cancel", "Annulla"), main: false) { [weak self] in self?.dismiss(animated: true) }
        for v in [text, close] as [UIView] { v.translatesAutoresizingMaskIntoConstraints = false; view.addSubview(v) }
        let g = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([text.topAnchor.constraint(equalTo: g.topAnchor, constant: 24), text.centerXAnchor.constraint(equalTo: g.centerXAnchor),
                                     text.widthAnchor.constraint(lessThanOrEqualTo: g.widthAnchor, constant: -40),
                                     close.bottomAnchor.constraint(equalTo: g.bottomAnchor, constant: -20), close.centerXAnchor.constraint(equalTo: g.centerXAnchor)])
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        layer?.frame = view.bounds
        guard let c = layer?.connection, let o = view.window?.windowScene?.interfaceOrientation else { return }
        // iOS 15 and 16 have no rotation angle: the older property does the same there
        if #available(iOS 17, *) {
            let a: CGFloat = o == .landscapeRight ? 0 : o == .landscapeLeft ? 180 : o == .portraitUpsideDown ? 270 : 90
            if c.isVideoRotationAngleSupported(a) { c.videoRotationAngle = a }
        } else if c.isVideoOrientationSupported {
            c.videoOrientation = AVCaptureVideoOrientation(rawValue: o.rawValue) ?? .portrait
        }
    }

    override func viewWillAppear(_ animated: Bool) { super.viewWillAppear(animated); queue.async { [session] in session.startRunning() } }
    override func viewWillDisappear(_ animated: Bool) { super.viewWillDisappear(animated); queue.async { [session] in session.stopRunning() } }

    func metadataOutput(_ o: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject], from c: AVCaptureConnection) {
        guard !finished, let s = (objects.first as? AVMetadataMachineReadableCodeObject)?.stringValue else { return }
        if let a = Address(s) {
            finished = true
            UINotificationFeedbackGenerator().notificationOccurred(.success)
            found?(a)
        } else {
            #if SECURITY
            text.text = T("This isn't EchoPad Security's QR code: it's in the Security tab.", "Non è il QR di EchoPad Security: lo trovi nella scheda Security.")
            #else
            text.text = T("This isn't EchoPad's QR code: it's in Settings → Connect.", "Non è il QR di EchoPad: lo trovi in Settings → Connect.")
            #endif
        }
    }
}
