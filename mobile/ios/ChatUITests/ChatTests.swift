import XCTest

/// Attach only to the disposable chat created by mobile/chat_probe.py.
final class ChatTests: XCTestCase {
    @MainActor
    func testNewTaskAndFollowUp() {
        continueAfterFailure = false
        let app = XCUIApplication()
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 10))
        func press(_ name: String) {
            let button = app.buttons[name].firstMatch
            XCTAssertTrue(button.waitForExistence(timeout: 12), name)
            button.tap()
        }
        func type(_ message: String) {
            let input = app.descendants(matching: .any)["remote-input"].firstMatch
            XCTAssertTrue(input.waitForExistence(timeout: 10))
            input.tap()
            input.typeText(message)
        }
        func capture(_ name: String) {
            let shot = XCTAttachment(screenshot: app.screenshot())
            shot.name = name
            shot.lifetime = .keepAlways
            add(shot)
        }
        press("New task")
        type("Edit the greeting")
        press("Start task")
        press("Review request")
        capture("Permission")
        press("Allow once")
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Saved greeting.txt.")).firstMatch.waitForExistence(timeout: 15))
        capture("First edit")
        type("Edit it again")
        press("Send message")
        press("Review request")
        press("Deny")
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "No files changed.")).firstMatch.waitForExistence(timeout: 15))
        capture("Denied second edit")
        type("Wait here")
        press("Send message")
        press("Stop")
        press("Stop task")
        XCTAssertTrue(app.staticTexts["Ready"].waitForExistence(timeout: 15))
    }
}
