import UIKit

enum Links {
    static let privacyPolicy = URL(string: "https://example.com/privacy")!
    static let support = URL(string: "http://trailmark-notes.app/support")!
}

final class SettingsViewController: UITableViewController {
    let rows = ["Privacy Policy", "Support"]

    func open(_ url: URL) {
        UIApplication.shared.open(url)
    }
}
