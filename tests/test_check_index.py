from kaos.harness import checks


def test_grouped_conflict_lookup_preserves_order_and_scope():
    rules = [
        checks.Rule(".", "import", "old"),
        checks.Rule("a", "call", "old", replacement="new"),
        checks.Rule("a/lib", "call", "old"),
        checks.Rule("a", "call", "new", replacement="old"),
        checks.Rule("b", "call", "old", replacement="another"),
        checks.Rule("a", "keyword", "old", keyword="flag"),
        checks.Literal("literal", ".", ".py", "old", "new"),
        checks.Literal("literal", "src", ".py", "new", ""),
        checks.Literal("literal", "src", ".py", "new", "other"),
        checks.Literal("literal", "src", ".ts", "new", "other"),
        checks.Setting("setting", "./file.json", "ui.opt", True),
        checks.Setting("setting", "file.json", "ui.opt", False),
        checks.Setting("setting", "file.json", "ui.another", False),
        checks.Regression("regression", "test_a.py", "check", "a" * 64, "b" * 64, 1),
        checks.Regression("regression", "test_a.py", "check", "a" * 64, "c" * 64, 1),
        checks.Regression("regression", "test_b.py", "check", "a" * 64, "c" * 64, 1),
    ]
    rows = [(rule, {"entry_id": str(i)}) for i, rule in enumerate(rules)]
    index = checks.ConflictIndex(iter(rows))
    assert index.find(rules[6]) == ["7", "8"]
    assert index.find(rules[10]) == ["11"]
    assert index.find(rules[13]) == ["14"]
    assert index.find(rules[1]) == ["2", "3"]
    for rule in rules:
        for skip in [None, *[str(i) for i in range(len(rows))]]:
            assert index.find(rule, skip) == checks._conflicts(rows, rule, skip)
