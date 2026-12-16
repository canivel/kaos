import AVFoundation
import Speech
import SwiftUI

/// A short, foreground-only recording. The caller receives text and decides what to do with it.
@MainActor
final class Dictation: ObservableObject {
    @Published private(set) var listening = false
    @Published private(set) var finishing = false
    @Published private(set) var hint = ""
    private var engine: AVAudioEngine?
    private var recognizer: SFSpeechRecognizer?
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var expiry: Task<Void, Never>?
    private var generation = UUID()
    var supported: Bool { SFSpeechRecognizer()?.supportsOnDeviceRecognition == true }

    func cancel(_ reason: String = "") {
        generation = UUID()
        expiry?.cancel()
        expiry = nil
        if let audio = engine {
            audio.stop()
            audio.inputNode.removeTap(onBus: 0)
            engine = nil
        }
        request?.endAudio()
        request = nil
        task?.cancel()
        task = nil
        recognizer = nil
        if listening { try? AVAudioSession.sharedInstance().setActive(false, options:.notifyOthersOnDeactivation) }
        listening = false
        finishing = false
        hint = reason
    }

    func finish() {
        guard listening, !finishing, let audio = engine else { return }
        finishing = true
        audio.stop()
        audio.inputNode.removeTap(onBus:0)
        engine = nil
        request?.endAudio()
        request = nil
        hint = "Transcribing on this device…"
        let id = generation
        expiry?.cancel()
        expiry = Task { [weak self] in
            try? await Task.sleep(for:.seconds(8))
            guard !Task.isCancelled, let self, self.generation == id else { return }
            self.cancel("No transcript received. Type or try again.")
        }
    }

    func begin(append: @escaping (String) -> Bool) {
        if listening { cancel("Dictation cancelled."); return }
        guard let local = SFSpeechRecognizer(), local.supportsOnDeviceRecognition,
              local.isAvailable else {
            hint = "Local speech is unavailable. Type your note."
            return
        }
        let mic = AVAudioApplication.shared.recordPermission
        let speech = SFSpeechRecognizer.authorizationStatus()
        if mic == .denied || speech == .denied || speech == .restricted {
            hint = "Speech or microphone access is off. Type your note or check Settings."
            return
        }
        if mic == .undetermined || speech == .notDetermined {
            // Permission sheets can background the review. Always require a new tap to record.
            Task {
                if mic == .undetermined, !(await AVAudioApplication.requestRecordPermission()) {
                    hint = "Microphone access is off. Type your note."
                    return
                }
                if speech == .notDetermined {
                    SFSpeechRecognizer.requestAuthorization { [weak self] permission in
                        Task { @MainActor in
                            self?.hint = permission == .authorized ? "Tap Dictate to start." :
                                "Speech access is off. Type your note."
                        }
                    }
                } else { hint = "Tap Dictate to start." }
            }
            return
        }
        guard mic == .granted, speech == .authorized else { return }
        let id = UUID()
        generation = id
        let stream = SFSpeechAudioBufferRecognitionRequest()
        stream.requiresOnDeviceRecognition = true
        stream.shouldReportPartialResults = false
        let audio = AVAudioEngine()
        let session = AVAudioSession.sharedInstance()
        do {
            try session.setCategory(.record, mode:.measurement)
            try session.setActive(true)
            listening = true
            let node = audio.inputNode
            let format = node.outputFormat(forBus:0)
            guard format.sampleRate > 0, format.channelCount > 0 else {
                cancel("No microphone available. Type your note.")
                return
            }
            node.installTap(onBus:0, bufferSize:1024, format:format) { buffer, _ in
                stream.append(buffer)
            }
            engine = audio
            recognizer = local
            request = stream
            task = local.recognitionTask(with:stream) { [weak self] result, error in
                let text = result?.isFinal == true ? result?.bestTranscription.formattedString : nil
                let failed = error != nil
                Task { @MainActor in
                    guard let self, self.generation == id else { return }
                    if let text {
                        self.cancel(append(text) ? "Review the transcript before sending." :
                                    "No text added. Try a shorter note or type it.")
                    } else if failed { self.cancel("Could not transcribe locally. Type or try again.") }
                }
            }
            audio.prepare()
            try audio.start()
            hint = "Listening on this device…"
            expiry = Task { [weak self] in
                try? await Task.sleep(for:.seconds(30))
                guard !Task.isCancelled, let self, self.generation == id else { return }
                self.finish()
            }
        } catch { cancel("Could not start dictation. Type your note.") }
    }
}
