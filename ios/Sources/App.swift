// EchoPad and EchoPad Security for iPhone and iPad (12/12/2026). Two small apps from the same code: a full-screen web view
// on the page served by the PC (EchoPad) or by the device with the camera (EchoPad Security, built with -D SECURITY).
import UIKit

@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    func application(_ app: UIApplication, configurationForConnecting session: UISceneSession,
                     options: UIScene.ConnectionOptions) -> UISceneConfiguration {
        let c = UISceneConfiguration(name: nil, sessionRole: session.role)
        c.delegateClass = SceneDelegate.self
        return c
    }
}

final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?
    private let main = MainController()

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options: UIScene.ConnectionOptions) {
        guard let scene = scene as? UIWindowScene else { return }
        let w = UIWindow(windowScene: scene)
        w.overrideUserInterfaceStyle = .dark
        w.tintColor = Look.accent
        w.rootViewController = main
        w.makeKeyAndVisible()
        window = w
    }

    func sceneDidBecomeActive(_ scene: UIScene) { main.wake() }
    func sceneWillResignActive(_ scene: UIScene) { main.sleep() }
}

/// Italian where the phone is in Italian, like the Security page.
func T(_ en: String, _ it: String) -> String { (Locale.preferredLanguages.first ?? "").hasPrefix("it") ? it : en }

/// A label that gets its height again when its width changes (first layout, rotation), so it never ends in "...".
private final class Wrapped: UILabel {
    override func layoutSubviews() {
        super.layoutSubviews()
        if preferredMaxLayoutWidth != bounds.width { preferredMaxLayoutWidth = bounds.width }
    }
}

enum Look {
    #if SECURITY
    static let back = UIColor(red: 11 / 255, green: 16 / 255, blue: 22 / 255, alpha: 1)
    #else
    static let back = UIColor(red: 7 / 255, green: 11 / 255, blue: 16 / 255, alpha: 1)        // the panel's own edges
    #endif
    static let card = UIColor(red: 20 / 255, green: 28 / 255, blue: 37 / 255, alpha: 1)
    static let dim = UIColor(red: 147 / 255, green: 161 / 255, blue: 176 / 255, alpha: 1)
    static let accent = UIColor(red: 123 / 255, green: 140 / 255, blue: 1, alpha: 1)

    static func label(_ size: CGFloat, _ color: UIColor = .white, bold: Bool = false) -> UILabel {
        let l = Wrapped()
        l.font = UIFontMetrics.default.scaledFont(for: .systemFont(ofSize: size, weight: bold ? .bold : .regular))
        l.adjustsFontForContentSizeCategory = true
        l.textColor = color
        l.numberOfLines = 0
        return l
    }

    static func button(_ text: String, main: Bool, _ action: @escaping () -> Void) -> UIButton {
        var c = UIButton.Configuration.filled()
        c.title = text
        c.baseBackgroundColor = main ? accent : card
        c.baseForegroundColor = main ? back : .white
        c.cornerStyle = .large
        c.contentInsets = NSDirectionalEdgeInsets(top: 14, leading: 18, bottom: 14, trailing: 18)
        return UIButton(configuration: c, primaryAction: UIAction { _ in action() })
    }
}
