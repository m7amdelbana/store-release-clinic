import AVFoundation
import UIKit

// Scans the QR code printed on trailhead signs.
final class ScanViewController: UIViewController {
    private let session = AVCaptureSession()

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        AVCaptureDevice.requestAccess(for: .video) { granted in
            guard granted else { return }
            DispatchQueue.main.async { self.startScanning() }
        }
    }

    private func startScanning() {
        let output = AVCaptureMetadataOutput()
        if session.canAddOutput(output) {
            session.addOutput(output)
        }
        session.startRunning()
    }
}
