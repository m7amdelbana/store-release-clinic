import UIKit

enum Links {
    static let privacyPolicy = URL(string: "https://trailmark-notes.app/privacy")!
    static let support = URL(string: "https://trailmark-notes.app/support")!
}

final class SettingsViewController: UITableViewController {
    let rows = ["Privacy Policy", "Support", "Delete account"]

    func open(_ url: URL) {
        UIApplication.shared.open(url)
    }

    func deleteAccount() async throws {
        try await AccountService.shared.deleteAccount()
    }
}
