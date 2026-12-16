import XCTest
import AVFoundation
@testable import KaosReview

final class DictationTests: XCTestCase {
    @MainActor
    func testMicrophoneDeniedKeepsTypedText() throws {
        #if targetEnvironment(simulator)
        guard AVAudioApplication.shared.recordPermission == .denied else {
            throw XCTSkip("Revoke microphone permission on the disposable simulator before testing.")
        }
        let voice = Dictation()
        var text = "Review this change"
        voice.begin { phrase in
            text = phrase
            return true
        }
        XCTAssertFalse(voice.listening)
        XCTAssertFalse(voice.finishing)
        XCTAssertEqual(text, "Review this change")
        XCTAssertTrue(voice.hint.contains("access is off") || voice.hint.contains("unavailable"))
        voice.cancel()
        XCTAssertTrue(voice.hint.isEmpty)
        #else
        throw XCTSkip("Simulator only.")
        #endif
    }

    func testKeepEditAfterReceipt() {
        var draft = NoteDraft()
        draft.text = "Already sent"
        let previous = draft.message
        draft.text = NoteSpeech.append(draft.text, "follow up")!
        draft.accepted(previous)
        XCTAssertEqual(draft.message, "Already sent follow up")
    }
}
