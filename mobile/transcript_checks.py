"""Check the same transcript boundaries in the actual Swift and Java helpers."""

from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import base64

ROOT = Path(__file__).resolve().parent
JAVA = ROOT / "android/app/src/main/java/com/canivel/kaos/localreview"
CASES = [
    ("", "Look again", "Look again"),
    ("Keep this", "  edit. ", "Keep this edit."),
    ("Already ", "spaced", "Already spaced"),
    ("x", "  a\tb\nc  ", "x a b c"),
    ("Typed", "   ", None),
    ("x", "a\0b", None),
    ("x", "\x00invalid", None),
    ("A", "a\u202eb", None),
    ("", "🎨" * 480, "🎨" * 480),
    ("", "🎨" * 481, None),
    ("a" * 478, "x", "a" * 478 + " x"),
    ("b" * 479, "x", None),
    ("🌙", "Está ótimo", "🌙 Está ótimo"),
]


def test():
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        swift = path / "main.swift"
        java = path / "Cases.java"
        swift.write_text("""
import Foundation
func decode(_ s: Substring) -> String {
    String(decoding: Data(base64Encoded: String(s))!, as: UTF8.self)
}
while let line = readLine() {
    let cols = line.split(separator:"|", omittingEmptySubsequences:false)
    let result = NoteSpeech.append(decode(cols[0]),decode(cols[1]))
    print(result.map { Data($0.utf8).base64EncodedString() } ?? "-")
}
""")
        java.write_text(r"""
package com.canivel.kaos.localreview;
import java.util.*;
import static java.nio.charset.StandardCharsets.UTF_8;
public final class Cases {
    static String decode(String s) { return new String(Base64.getDecoder().decode(s), UTF_8); }
    public static void main(String[] args) {
        Scanner input = new Scanner(System.in);
        while (input.hasNextLine()) {
            String[] args2 = input.nextLine().split("\\|", -1);
            String s = NoteSpeech.append(decode(args2[0]),decode(args2[1]));
            System.out.println(s == null ? "-" : Base64.getEncoder().encodeToString(s.getBytes(UTF_8)));
        }
    }
}
""")
        binary = path / "check"
        run(["swiftc", ROOT / "ios/KaosReview/NoteSpeech.swift", swift, "-o", binary], check=True)
        run(["javac", "-d", tmp, JAVA / "NoteSpeech.java", java], check=True)

        def encode(value):
            return base64.b64encode(value.encode()).decode() if value is not None else "-"

        text = "".join(f"{encode(a)}|{encode(b)}\n" for a, b, _ in CASES)
        expected = [encode(c) for _, _, c in CASES]
        for args in ([binary], ["java", "-cp", tmp, "com.canivel.kaos.localreview.Cases"]):
            actual = run(args, input=text, capture_output=True, text=True, check=True).stdout.splitlines()
            assert len(actual) == len(expected)
            assert actual == expected, [i for i, v in enumerate(actual) if v != expected[i]]
        print(f"{len(CASES)} transcript cases passed on Swift and Java.")


if __name__ == "__main__":
    test()
