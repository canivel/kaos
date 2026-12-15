"""Windows relative paths in Factory plan checks."""

from kaos.harness.plan_checks import edit_targets


def test_backslash_relative_path():
    assert edit_targets("edit src\\lib.py") == ["src/lib.py"]


def test_backslash_nested_path():
    assert edit_targets("update src\\pkg\\mod.py") == ["src/pkg/mod.py"]


def test_backslash_with_dot_slash():
    assert edit_targets("edit .\\src\\a.py") == ["src/a.py"]


def test_backslash_mixed_separators():
    assert edit_targets("modify src\\pkg/mod.py") == ["src/pkg/mod.py"]


def test_backslash_distinct_in_order():
    task = "edit src\\a.py then update src\\b.py, then edit src\\a.py again"
    assert edit_targets(task) == ["src/a.py", "src/b.py"]


def test_backslash_traversal_excluded():
    assert edit_targets("edit ..\\secrets.py") == []
    assert edit_targets("edit src\\..\\..\\x.py") == []


def test_backslash_absolute_excluded():
    assert edit_targets("edit \\etc\\passwd") == []


def test_drive_path_excluded():
    assert edit_targets("edit C:\\Windows\\x.py") == []


def test_unc_path_excluded():
    assert edit_targets("edit \\\\server\\share\\x.py") == []


def test_backslash_negated_excluded():
    assert edit_targets("do not edit src\\a.py") == []


def test_backslash_preserves_case():
    assert edit_targets("EDIT Src\\Thing.PY") == ["Src/Thing.PY"]
