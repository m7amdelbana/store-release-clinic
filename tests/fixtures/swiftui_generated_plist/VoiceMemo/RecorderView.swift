import AVFoundation
import SwiftUI

struct RecorderView: View {
    @State private var recorder: AVAudioRecorder?

    var body: some View {
        Button("Record") { start() }
    }

    private func start() {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("memo.m4a")
        recorder = try? AVAudioRecorder(url: url, settings: [:])
        recorder?.record()
    }
}
