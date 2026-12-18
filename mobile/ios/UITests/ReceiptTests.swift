import XCTest
import UIKit

/// The probe launches and pairs the disposable client before this test attaches.
final class ReceiptTests: XCTestCase {
    @MainActor
    func testContrastMeasurement() throws {
        func sample(_ color: UIColor) -> UIImage {
            let bounds = CGRect(x: 0, y: 0, width: 100, height: 40)
            return UIGraphicsImageRenderer(bounds: bounds).image { ctx in
                UIColor.black.setFill()
                ctx.fill(bounds)
                color.setFill()
                ctx.fill(CGRect(x: 30, y: 10, width: 40, height: 20))
            }
        }
        XCTAssertEqual(try XCTUnwrap(measuredContrast(sample(.white))), 21, accuracy: 0.05)
        XCTAssertLessThan(try XCTUnwrap(measuredContrast(sample(.darkGray))), 7)
        XCTAssertEqual(try XCTUnwrap(measuredContrast(sample(.black))), 1, accuracy: 0.05)
    }

    @MainActor
    func testReviewBeforeResending() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 10))
        func reveal(_ item: XCUIElement) {
            for _ in 0..<4 {
                if item.isHittable && item.frame.midY < app.frame.maxY - 45 { return }
                app.scrollViews.firstMatch.swipeUp()
            }
            XCTAssertTrue(item.isHittable)
        }
        func auditViewport() throws {
            try app.performAccessibilityAudit()
        }
        func capture(_ name: String) {
            let image = XCTAttachment(screenshot: app.screenshot())
            image.name = name
            image.lifetime = .keepAlways
            add(image)
        }
        let review = app.buttons["Endorse changes"].firstMatch
        XCTAssertTrue(review.waitForExistence(timeout: 10))
        try auditViewport()
        reveal(review)
        review.tap()
        let confirm = app.sheets.buttons["Endorse changes"]
        XCTAssertTrue(confirm.waitForExistence(timeout: 5))
        confirm.tap()
        XCTAssertTrue(app.staticTexts["Endorsed. The owner can apply these changes."].waitForExistence(timeout: 12))
        let field = app.textFields["Add a note"]
        XCTAssertTrue(field.waitForExistence(timeout: 10))
        reveal(field)
        field.tap()
        field.typeText("Reviewed\n")
        XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 4))
        XCTAssertEqual(field.value as? String, "Reviewed")
        let send = app.buttons["Send note"]
        reveal(send)
        capture("Review draft")
        send.tap()
        let retry = app.buttons["Review resend"]
        XCTAssertTrue(retry.waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts["Reviewed"].waitForExistence(timeout: 15))
        XCTAssertEqual(field.value as? String, "Reviewed")
        reveal(retry)
        retry.tap()
        XCTAssertTrue(app.buttons["Send again"].waitForExistence(timeout: 4))
        let keep = app.alerts.buttons["Keep draft"]
        XCTAssertTrue(keep.waitForExistence(timeout: 4))
        capture("Confirm a resend")
        keep.tap()
        XCTAssertTrue(app.alerts.firstMatch.waitForNonExistence(timeout: 5))
        XCTAssertTrue(retry.waitForExistence(timeout: 4))
        XCTAssertEqual(field.value as? String, "Reviewed")
        // Check the full message about delivery and the session controls below the draft.
        app.scrollViews.firstMatch.swipeUp()
        let disconnect = app.buttons["Disconnect"]
        let bottom = app.frame.maxY - 35
        if disconnect.frame.maxY > bottom { app.scrollViews.firstMatch.swipeUp() }
        XCTAssertTrue(disconnect.isHittable)
        XCTAssertLessThanOrEqual(disconnect.frame.maxY, bottom)
        capture("Review after decline")
        XCTAssertTrue(app.staticTexts["Delivery uncertain. Check the discussion and build before trying again."].exists)
        // Also verify the actual rendered text independently of the system audit.
        let note = app.staticTexts["Reviewed"]
        if !note.isHittable { app.scrollViews.firstMatch.swipeDown(velocity: .slow) }
        XCTAssertTrue(note.isHittable)
        let foreground = try XCTUnwrap(measuredContrast(note.screenshot().image))
        print("Discussion note contrast", foreground)
        XCTAssertGreaterThanOrEqual(foreground, 7)
        // Compare the same starting viewport before and after endorsement.
        let heading = app.staticTexts["Ready for review"]
        for _ in 0..<5 {
            if heading.isHittable && heading.frame.minY >= app.scrollViews.firstMatch.frame.minY { break }
            app.scrollViews.firstMatch.swipeDown()
        }
        XCTAssertTrue(heading.isHittable)
        try auditViewport()
    }
}
