import Foundation

final class AccountService {
    static let shared = AccountService()
    private let base = URL(string: "https://api.trailmark-notes.app/v1")!

    func signIn(googleToken: String?) {}

    func createUser(withEmail email: String, password: String) async throws {
        var request = URLRequest(url: base.appendingPathComponent("users"))
        request.httpMethod = "POST"
        _ = try await URLSession.shared.data(for: request)
    }

    func deleteAccount() async throws {
        var request = URLRequest(url: base.appendingPathComponent("me"))
        request.httpMethod = "DELETE"
        _ = try await URLSession.shared.data(for: request)
    }
}
