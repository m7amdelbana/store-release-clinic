import StoreKit

@MainActor
final class Store {
    func buyOfflineMaps() async throws {
        let products = try await Product.products(for: ["offline_maps"])
        guard let maps = products.first else { return }
        _ = try await maps.purchase()
    }

    func restorePurchases() async throws {
        try await AppStore.sync()
    }
}
