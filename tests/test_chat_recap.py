"""Local summaries use the last assistant response and the current edit only."""

from kaos.harness.recap import fallback
from kaos.harness.workspace import Workspace, WorkspaceError


def test_changes_are_relative_to_the_turn_and_ignore_preexisting_files(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    (root / "existing.md").write_text("private draft")
    with Workspace(root) as ws:
        before = ws.snapshot()
        (root / "guide.md").write_text("new")
        files = ws.changed_files(before)
        note = fallback(ws, before, files, "I have completed the requested changes.", "stop", True)
        assert "Added `guide.md`" in note
        assert "existing.md" not in note and "private draft" not in note
        assert "Matching Kaos checks passed." in note and "Preview" in note
        assert not fallback(ws, before, [], "Done", "stop", False)
        assert not fallback(
            ws, before, files, "The guide explains the new shortcode. Try it.", "stop", True
        )
        (root / "guide.md").unlink()
        note = fallback(ws, before, ws.changed_files(before), "Done", "stop", False)
        assert not note


def test_missing_snapshot_and_untrusted_names_do_not_break_the_reply():
    class Unavailable:
        def _shadow(self, *args):
            raise WorkspaceError("unavailable")

    names = ["a`\n# heading.md", "x.md", "y.md", "z.md", "other.md"]
    note = fallback(Unavailable(), "abc", names, "", "end_turn", False)
    assert "Changed `a??# heading.md`" in note
    assert "1 more file changed" in note and "other.md" not in note
    assert "no confirmed test result" in note
