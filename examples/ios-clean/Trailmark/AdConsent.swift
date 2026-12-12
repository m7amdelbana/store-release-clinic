import AppTrackingTransparency
import GoogleMobileAds

enum AdConsent {
    static func start() {
        ATTrackingManager.requestTrackingAuthorization { _ in
            MobileAds.shared.start()
        }
    }
}
