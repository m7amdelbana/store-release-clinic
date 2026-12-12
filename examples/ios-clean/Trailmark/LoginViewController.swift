import AuthenticationServices
import GoogleSignIn
import UIKit

final class LoginViewController: UIViewController {
    func signInWithGoogle() {
        GIDSignIn.sharedInstance.signIn(withPresenting: self) { result, error in
            guard let user = result?.user else { return }
            AccountService.shared.signIn(googleToken: user.idToken?.tokenString)
        }
    }

    func signInWithApple() {
        let request = ASAuthorizationAppleIDProvider().createRequest()
        request.requestedScopes = [.fullName, .email]
        let controller = ASAuthorizationController(authorizationRequests: [request])
        controller.performRequests()
    }

    func createAccount(email: String, password: String) async throws {
        try await AccountService.shared.createUser(withEmail: email, password: password)
    }
}
