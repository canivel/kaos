"""A standalone passive acknowledgement still gets the derived recap."""

from kaos.harness.recap import fallback
from kaos.harness.workspace import WorkspaceError


class Unavailable:
    def _shadow(self, *args):
        raise WorkspaceError("unavailable")


def test_passive_acknowledgement_gets_the_recap():
    for final in (
        "All requested changes have been completed.",
        "All requested changes have been completed",
        "The requested changes have been made.",
        "All changes have been implemented!",
    ):
        note = fallback(Unavailable(), "abc", ["guide.md"], final, "end_turn", True)
        assert "Added `guide.md`" in note or "Changed `guide.md`" in note
        assert "Matching Kaos checks passed." in note


def test_acknowledgement_with_further_content_is_kept():
    final = "All requested changes have been completed. The guide now explains the shortcode."
    assert not fallback(Unavailable(), "abc", ["guide.md"], final, "end_turn", True)


def test_active_acknowledgement_still_gets_the_recap():
    note = fallback(
        Unavailable(), "abc", ["guide.md"], "I have completed the requested changes.", "stop", True
    )
    assert "Changed `guide.md`" in note


def test_unrelated_work_summary_is_not_a_changes_acknowledgement():
    for text in ("All requested tasks have been completed.", "All requested changess have been made."):
        assert not fallback(Unavailable(), "abc", ["guide.md"], text, "stop", True)
