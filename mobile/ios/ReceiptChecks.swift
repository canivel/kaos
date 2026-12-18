// Exercise the same client code as the simulator. Only accept a temporary local
// invitation on standard input. No code, message or receipt is written to disk.
import Foundation

@main
struct ReceiptChecks {
    @MainActor static func main() async throws {
        guard let port = readLine(), let code = readLine() else { throw URLError(.badURL) }
        let session = ReviewSession()
        await session.pair(code,port:port)
        precondition(session.connected)
        while session.build == nil && session.connected {
            await session.send()
            try await Task.sleep(for:.milliseconds(120))
        }
        let original = "Test the interrupted receipt"
        session.draft.text = original
        await session.send("note",text:original,ticket:session.build?.ticket)
        precondition(session.draft.needsConfirmation && session.build == nil)
        await session.send()
        guard let build = session.build else { throw URLError(.badServerResponse) }
        precondition(build.notes?.filter({ $0.text == original }).count == 1)
        session.draft.text = "A different note"
        precondition(!session.draft.needsConfirmation)
        await session.send("note",text:session.draft.message,ticket:build.ticket)
        precondition(session.draft.text.isEmpty)
        session.draft.text = "Must clear on revocation"
        while session.connected {
            try await Task.sleep(for:.milliseconds(150))
            await session.send()
        }
        precondition(session.draft.text.isEmpty && session.build == nil)
        print("Lost receipt, retained draft, confirmed edit and revocation passed.")
    }
}
