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


def test_scan_index_preserves_rank_and_scope_across_rule_types():
    import random

    rng = random.Random(3141)
    rules = [
        checks.Setting("setting", "src/options.json", "ui.flag", True),
        checks.Setting("setting", "options.json", "ui.flag", False),
        checks.Regression("regression", "test_a.py", "check", "a" * 64, "b" * 64, 1),
        checks.Literal("qualified", "src", ".ts", "api.old(", "api.next("),
    ]
    dirs = [".", "./src", "src/lib", "src2", "lib", "É/reports", "src/lib/deep"]
    names = [".py", "same.py", "code.PY", "options.json", "app.ts", "config", "file.spec.ts"]
    for directory in dirs:
        rules.append(checks.Rule(directory, "call", "old"))
        for suffix in ["", ".ts", ".py", ".json"]:
            rules.append(checks.Literal("literal", directory, suffix, "old", "new"))

    for _ in range(5):
        rng.shuffle(rules)
        rows = [(rule, {"entry_id": str(i)}) for i, rule in enumerate(rules)]
        index = checks._ScanIndex(iter(rows))
        for prefix in ["", "src/", "src2/", "./src/", "src/lib/test/", "É/reports/", "other/"]:
            for name in names:
                path = prefix + name
                expected = [
                    (rule, entry)
                    for rule, entry in rows
                    if not isinstance(rule, checks.Regression)
                    and (not isinstance(rule, checks.Rule) or path.endswith(".py"))
                    and rule.applies(path)
                ]
                assert index.applicable(path) == expected
    assert checks._ScanIndex([]).applicable("src/same.py") == []
