// Compile with Session.swift on macOS. This test does not use a device or network.
import Foundation

@main
struct DraftChecks {
    static func main() {
        var draft = NoteDraft()
        draft.text = "  Keep the change. "
        let sent = draft.message
        precondition(sent == "Keep the change." && !draft.needsConfirmation)
        draft.interrupted(sent)
        precondition(draft.needsConfirmation && draft.message == sent)
        draft.text = "Follow up tomorrow"
        precondition(!draft.needsConfirmation)
        draft.accepted(sent)
        precondition(draft.message == "Follow up tomorrow")
        draft.interrupted(draft.message)
        precondition(draft.needsConfirmation)
        draft.accepted(draft.message)
        precondition(draft.text.isEmpty && !draft.needsConfirmation)
        print("Unconfirmed draft, new edit and receipt checks passed.")
    }
}
