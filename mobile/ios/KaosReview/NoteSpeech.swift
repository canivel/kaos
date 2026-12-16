import Foundation

enum NoteSpeech {
    static func append(_ original: String, _ transcript: String) -> String? {
        let spoken = transcript.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
        guard !spoken.isEmpty else { return nil }
        let next = original + (original.isEmpty || original.hasSuffix(" ") ? "" : " ") + spoken
        guard next.unicodeScalars.count <= 480,
              next.rangeOfCharacter(from: .controlCharacters.union(.newlines)) == nil else { return nil }
        return next
    }
}
