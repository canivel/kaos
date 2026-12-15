"""Focused tests for kaos.harness.plan_checks.edit_targets."""

from kaos.harness.plan_checks import edit_targets


def test_single_edit_verb():
    assert edit_targets("Edit tests/test_foo.py to fix the bug") == ["tests/test_foo.py"]


def test_all_verbs():
    for verb in (
        "edit",
        "update",
        "modify",
        "change",
        "delete",
        "remove",
        "overwrite",
        "append to",
    ):
        assert edit_targets(f"Please {verb} src/lib.py now") == ["src/lib.py"]


def test_add_test_phrases():
    assert edit_targets("Add a test in tests/test_bar.py") == ["tests/test_bar.py"]
    assert edit_targets("add a regression test to tests/test_baz.py") == ["tests/test_baz.py"]
    assert edit_targets("Add coverage in tests/test_cov.py") == ["tests/test_cov.py"]


def test_case_insensitive_verb_preserves_path_case():
    assert edit_targets("EDIT Tests/Test_Foo.PY") == ["Tests/Test_Foo.PY"]
    assert edit_targets("eDiT src/Thing.py") == ["src/Thing.py"]


def test_optional_the_file_and_wrappers():
    assert edit_targets("edit the file src/a.py") == ["src/a.py"]
    assert edit_targets("update `src/a.py`") == ["src/a.py"]
    assert edit_targets('modify "src/a.py"') == ["src/a.py"]
    assert edit_targets("change 'src/a.py'") == ["src/a.py"]


def test_optional_dot_slash_and_trailing_punctuation():
    assert edit_targets("edit ./src/a.py.") == ["src/a.py"]
    assert edit_targets("delete src/a.py!") == ["src/a.py"]
    assert edit_targets("remove src/a.py;") == ["src/a.py"]


def test_distinct_in_order():
    task = "edit src/a.py then update src/b.py, then edit src/a.py again"
    assert edit_targets(task) == ["src/a.py", "src/b.py"]


def test_no_absolute_paths():
    assert edit_targets("edit /etc/passwd") == []
    assert edit_targets("edit C:\\Windows\\x.py") == []


def test_no_traversal():
    assert edit_targets("edit ../secrets.py") == []
    assert edit_targets("edit src/../../x.py") == []


def test_no_urls():
    assert edit_targets("edit https://example.com/a.py") == []
    assert edit_targets("change http://x.io/b.py") == []


def test_negated_edits_excluded():
    assert edit_targets("do not edit tests/test_foo.py") == []
    assert edit_targets("don't modify src/a.py") == []
    assert edit_targets("never change src/a.py") == []
    assert edit_targets("without touching src/a.py") == []


def test_bare_mentions_excluded():
    assert edit_targets("tests/test_foo.py is fine") == []
    assert edit_targets("read src/a.py and run the tests") == []
    assert edit_targets("run pytest on tests/test_foo.py") == []


def test_no_extension_excluded():
    assert edit_targets("edit src/a") == []
    assert edit_targets("delete src") == []


def test_empty_and_non_string():
    assert edit_targets("") == []
    assert edit_targets(None) == []
    assert edit_targets(42) == []


def test_single_file_directive_needs_a_complete_first_sentence():
    from kaos.harness.plan_checks import single_target

    assert single_target("Edit only episode.py. Preserve the arguments.") == "episode.py"
    assert single_target(r"Edit only `src\foo.ts`. Change one call.") == "src/foo.ts"
    assert single_target("Edit only a.py and b.py.") is None
    assert single_target("Edit only a.py, b.py.") is None
    assert single_target("Do not edit only a.py.") is None
    assert single_target("Edit only ../a.py.") is None
    assert single_target("Edit only the first section of a.py.") is None
