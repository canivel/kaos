"""Independent examples for state transitions, projections and planner contradictions."""

from itertools import product
from types import SimpleNamespace

import pytest
from kaos.harness import decision_cases, state_checks

TRACE = "Start at 2. Apply signed changes in order. Clamp to [0, 4] after each step. Report the level after each step."
COUNT = "Uses path. Count visits to any previously visited level including the initial level."


def row(name, args, expected):
    return dict(file=name + ".py", call=name, args=args, expect=expected)


def infer(
    rule=TRACE, caller=COUNT, *, samples=(), saved=(), observed=None, names=None, params="steps"
):
    text = f"path.py: path({params}) {rule}\nsummary.py: summary({params}) {caller}"
    unit = SimpleNamespace(files=["path.py", "summary.py"], examples=list(samples))
    facts = observed or [("path", [[1, -2, 1]], [3, 1, 2])]
    audit = {}
    decision_cases.derived_examples(
        text, facts, [unit], saved, names or {"path": {"path.py"}}, audit=audit
    )
    return unit.examples, audit


def test_each_clamp_changes_the_next_step():
    model = state_checks.counter(TRACE)
    for xs in product([-6, -2, 0, 2, 6], repeat=4):
        expected = []
        level = 2
        for x in xs:
            level = sorted([0, level + x, 4])[1]
            expected.append(level)
        assert model.run([list(xs)]) == expected
    assert model.run([[False]]) is None
    assert model.run([[10**10]]) is None
    assert model.run([[1] * 65]) is None
    assert model.run([[], 0]) is None


def test_recalculate_guesses_without_using_proposed_answers():
    inputs = [[-3, 2], [4, -1, -1], [1, 0, 0]]
    samples = [row("summary", [x], 100) for x in inputs]
    examples, audit = infer(samples=samples)
    assert audit["corrected"] == 3
    assert [c["expect"] for c in examples] == [1, 1, 2]
    assert all(c["expect"] == 100 for c in samples)


@pytest.mark.parametrize(
    "changes",
    [
        dict(rule=TRACE + " Reset every fifth step."),
        dict(rule=TRACE.replace("signed", "positive")),
        dict(rule=TRACE.replace("[0, 4]", "[4, 0]")),
        dict(names={"path": {"unknown.py"}}),
        dict(names={"path": {"path.py", "b.py"}}),
        dict(observed=[("path", [[1, 2]], [3, 5])]),
        dict(saved=[dict(examples=[row("path", [[1, 2]], [3, 5])])]),
        dict(caller=COUNT + " Ignore the first event."),
        dict(saved=[dict(examples=[row("summary", [[1, -2, 1]], 99)])]),
    ],
)
def test_ambiguous_or_contradictory_rule_never_changes_caller(changes):
    sample = row("summary", [[3, -2]], 7)
    examples, audit = infer(samples=[sample], **changes)
    assert sample in examples and not audit


def test_pair_conflict_never_uses_model_as_an_oracle():
    helper = "For ordered [account,amount] pairs return the allocations per account entry."
    caller = "Calls path. Return total amount minus total allocations."
    observed = [("path", [[[1, 4], [1, 6]], 7], [4, 3])]
    args = [[[2, 3], [1, 4]], 6]
    a, b = row("path", args, [3, 4]), row("summary", args, 2)
    kwargs = dict(observed=observed, params="items,limit", samples=[a, b])
    examples, audit = infer(helper, caller, **kwargs)
    assert audit == {"inconsistent_pairs": 1}
    assert examples == [a, row("summary", observed[0][1], 3)]
    assert b in infer(helper, caller, **kwargs, saved=[dict(examples=[b])])[0]
    assert b in infer(helper, caller + " Plus tax.", **kwargs)[0]
    assert b in infer(helper, caller.replace("amount", "price"), **kwargs)[0]
    assert b in infer(helper.replace("account,amount", "amount,amount"), caller, **kwargs)[0]


@pytest.mark.parametrize(
    "rule,answer",
    [
        ("sum of absolute differences between adjacent values", 7),
        ("count increases between consecutive readings", 1),
        ("count decreases between consecutive readings", 1),
        ("number of duplicate results after their first appearance", 1),
        ("last output", 6),
    ],
)
def test_scalar_projections_on_observed_sequences(rule, answer):
    examples, _ = infer(
        "Compute the encoded samples.",
        "Uses path. Return the " + rule + ".",
        observed=[("path", ["source"], [3, 1, 1, 6])],
    )
    assert examples == [row("summary", ["source"], answer)]


def test_exhaustion_uses_a_confirmed_limit_without_guessing_partial_grants():
    helper = (
        "For ordered [team,request] integer pairs return the grant for each application. "
        "Requests are positive. Total grants for each team cannot exceed limit. A team may appear again."
    )
    caller = "Uses path. Return total request minus total grants."
    examples, _ = infer(
        helper,
        caller,
        observed=[("path", [[[7, 5], [8, 3], [7, 6]], 8], [4, 2, 4])],
        params="items,limit",
    )
    extra = [[[7, 5], [8, 3], [7, 6], [7, 5]], 8]
    assert row("path", extra, [4, 2, 4, 0]) in examples
    assert row("summary", extra, 9) in examples
    for desc in [helper + " Refunds allowed.", helper.replace("team may", "team may not")]:
        cases, _ = infer(
            desc, caller, observed=[("path", [[[7, 8]], 8], [8])], params="items,limit"
        )
        assert all(c["args"] != [[[7, 8], [7, 8]], 8] for c in cases)


def test_counter_and_projection_share_limited_slots_and_recheck_unusual_inputs():
    caller = "Uses path. Count decreases between successive readings."
    examples, _ = infer(caller=caller)
    assert [c["call"] for c in examples] == ["path", "summary", "path"]
    assert examples[1]["expect"] == 1
    # A model-proposed sequence can require a correction even when it was
    # absent from the original project tests and boundary probes.
    checks = [row("path", [[8, -1, -7, 3, 2]], []), row("summary", [[8, -1, -7, 3, 2]], 400)]
    evidence = SimpleNamespace(files=["path.py", "summary.py"], examples=[])
    decision_cases.derived_examples(
        f"path.py: path(s) {TRACE}\nsummary.py: summary(s) {caller}",
        [("path", [[1, -2, 1]], [3, 1, 2])],
        [evidence],
        [],
        {"path": {"path.py"}},
        recheck=checks,
    )
    assert evidence.examples == [
        row("path", checks[0]["args"], [4, 3, 0, 3, 4]),
        row("summary", checks[1]["args"], 2),
    ]


def test_rolling_stats_recheck_shapes_and_independently_compute():
    from kaos.harness.trace_operations import parse

    for op, fn in [
        ("minimum", min),
        ("maximum", max),
        ("sum", sum),
        ("unique count", lambda a: len(set(a))),
    ]:
        doc = f"After every integer reading report the {op} of the last span readings including the current reading. span is positive."
        model = parse(("v", "span"), doc)
        for values in product((-2, 0, 2), repeat=4):
            for k in range(1, 6):
                queue = []
                expected = []
                for value in values:
                    queue.append(value)
                    if len(queue) > k:
                        queue.pop(0)
                    expected.append(fn(queue))
                assert model.run([list(values), k]) == expected
        assert model.run([[1], False]) is None
        assert model.run([[1], 0]) is None
        assert model.run([[None], 2]) is None
        assert parse(("v", "span"), doc + " Ignore ties.") is None
        assert parse(("v", "n"), doc) is None


def test_consumption_direction_and_order():
    from kaos.harness.trace_operations import parse

    for schema, rows in [
        ("limit,work", [[5, 3], [1, 2], [7, 0]]),
        ("work,limit", [[3, 5], [2, 1], [0, 7]]),
    ]:
        for rule, expected in [
            ("serve old queue first, then add work", [3, 4, 0]),
            ("add work first, then serve up to limit", [0, 1, 0]),
        ]:
            text = f"Each integer pair [{schema}] means {rule}. Both are nonnegative. Return queue after each tick, initially zero."
            model = parse(("rows",), text)
            assert model.run([rows]) == expected
            assert model.run([[[-1, 1]]]) is None
            assert model.run([[[1, 2, 3]]]) is None
            assert parse(("rows",), text + " Reset every day.") is None
            assert parse(("rows",), text.replace(schema, "fee,work")) is None
    rows = [[[1, 0], [0, 1], [2, 0]]]
    examples, _ = infer(
        text,
        "Calls path. Return the length of the longest consecutive run of positive levels or zero.",
        params="rows",
        observed=[("path", rows, [1, 0, 2])],
    )
    assert row("summary", rows, 1) in examples


def test_filters_use_only_confirmed_arguments_and_exclude_unknowns_explicitly():
    from kaos.harness.trace_operations import filtered

    def compute(rule, values=(None, 0, 4, 3)):
        return filtered(
            ("xs",),
            "distances",
            ("xs", "cutoff"),
            rule,
            [(["a"], list(values))],
            [["a", 3], ["b", 7]],
        )

    for op, expected in [
        ("greater than", 1),
        ("at least", 2),
        ("equal to", 1),
        ("at most", 2),
        ("below", 1),
    ]:
        rule = f"Count known readings {op} cutoff, where cutoff is nonnegative."
        pairs = compute(rule)
        assert (["a", 3], expected) in pairs
        assert all(x[0] == "a" for x, _ in pairs)
        assert not compute(rule.replace("known ", ""))
        assert not compute(rule + " Stop after a match.")
        assert not compute(rule, [1, False])


def test_map_reduce_refuses_ambiguous_rounding_and_partial_observations():
    spec = """a.py: unit(x,w) Return the ceiling of x / w. x is a signed integer and w is a positive integer.
b.py: required(xs,w) Sum unit for each value independently."""

    def cases(doc=spec, visible=None):
        u = SimpleNamespace(files=["a.py", "b.py"], examples=[])
        decision_cases.derived_examples(
            doc, visible or [("unit", [5, 3], 2)], [u], [], {"unit": {"a.py"}}, audit={}
        )
        return u.examples

    assert cases()[0] == dict(file="b.py", call="required", args=[[5, 5, 0, 3], 3], expect=5)
    assert not cases(visible=[("unit", [6, 3], 2)])
    assert not cases(visible=[("unit", [5, 3], 1)])
    assert not cases(visible=[("unit", [5, 0], 1)])
    assert not cases(visible=[("unit", [True, 3], 1)])
    assert not cases(spec + " Except negative numbers.")
    assert not cases(spec.replace("b.py", "b.mjs"))
    assert not cases(spec.replace("xs,w", "xs,h"))
    assert not cases(spec.replace("Sum unit", "Sum UNIT"))


def test_mapped_counts_include_negative_bins_and_sort_numerically():
    spec = """a.py: classify(x,width) Return the floor of x / width. x is a signed integer and width is a positive integer.
b.py: bucket(inputs,width) Call classify on each value to return [index,count] pairs sorted by numeric index for nonempty buckets."""
    inputs = [[-1, 20, -3, 4, 22], 2]
    u = SimpleNamespace(
        files=["a.py", "b.py"], examples=[dict(file="b.py", call="bucket", args=inputs, expect=[])]
    )
    decisions = {}
    decision_cases.derived_examples(
        spec, [("classify", [-3, 2], -2)], [u], [], {"classify": {"a.py"}}, audit=decisions
    )
    assert decisions["corrected"] == 1
    assert u.examples[0]["expect"] == [[-2, 1], [-1, 1], [2, 1], [10, 1], [11, 1]]


def test_prefix_contributions_with_different_clock_size():
    doc = """a.py: elapsed(x,y) Distance from x to y, wrap around if end is earlier. Equal means zero. Inputs 0 to 11.
b.py: over(pairs,n) Calls elapsed. Given [start,end] pairs, return excess ticks contributed by each interval after crossing cumulative n."""
    probes = [[[10, 2], [0, 7], [5, 5], [6, 8]], 5]
    u = SimpleNamespace(
        files=["a.py", "b.py"], examples=[dict(file="b.py", call="over", args=probes, expect=[0])]
    )
    decision_cases.derived_examples(
        doc, [("elapsed", [11, 2], 3)], [u], [], {"elapsed": {"a.py"}}, audit={}
    )
    assert u.examples[0]["expect"] == [0, 6, 0, 2]


def test_prefix_totals_conserve_weights_and_decline_conflicting_evidence():
    doc = """a.py: weight(n,weights) Nonnegative integer n. weights is a nonempty list of per-item weights. The last weight repeats indefinitely. Return the total.
b.py: combined(chunks,weights) Calls weight. Return incremental weights per chunk as if they were one continuous stream."""

    def planned(rule, saved=()):
        u = SimpleNamespace(
            files=["a.py", "b.py"],
            examples=[
                dict(file="b.py", call="combined", args=[[1, 0, 1, 1, 3], [1, 3, 2]], expect=[]),
                dict(file="a.py", call="weight", args=[7, [1, 3, 2]], expect=40),
            ],
        )
        audit = {}
        decision_cases.derived_examples(
            rule, [("weight", [5, [2, 5]], 22)], [u], saved, {"weight": {"a.py"}}, audit=audit
        )
        return [r["expect"] for r in u.examples]

    assert planned(doc)[:2] == [[1, 0, 3, 2, 6], 14]
    assert planned(doc.replace("indefinitely", "until n reaches twenty")) == [[], 40]
    assert (
        planned(
            doc,
            [dict(examples=[dict(file="b.py", call="combined", args=[[3], [1, 2]], expect=[6])])],
        )[0]
        == []
    )


def test_three_events_separate_incremental_and_cumulative_results():
    doc = """a.py: cycle(x,y) Duration from x to y. Wrap if end is earlier. Equal means zero. Inputs 0 to 23.
b.py: usage(shifts,n) Uses cycle. Given [start,end] pairs, return excess hours contributed by each shift after crossing cumulative n."""

    def check(a, value):
        return dict(file="b.py", call="usage", args=a, expect=value)

    first = check([[[22, 1], [2, 6]], 3], [0, 4])
    second = check([[[1, 4], [2, 4]], 1], [2, 2])
    single = check([[[0, 1]], 5], [0])
    u = SimpleNamespace(files=["a.py", "b.py"], examples=[first, second, single])
    audit = {}
    decision_cases.derived_examples(
        doc, [("cycle", [22, 1], 3)], [u], [], {"cycle": {"a.py"}}, audit=audit
    )
    assert first in u.examples and single in u.examples
    assert check([[[22, 1]] * 3, 3], [0, 3, 3]) in u.examples


def test_state_length_requires_every_literal_prefix_and_respects_saved_answers():
    events = [("path", ["a"], "a"), ("path", ["a!"], ""), ("path", ["a!b"], "b")]
    caller = "Uses path. Return output length after each event."
    args = ["a!b"]
    samples = [row("summary", args, [1, 1, 2])]
    cases, stats = infer("Return current output.", caller, observed=events, samples=samples)
    assert row("summary", args, [1, 0, 1]) in cases
    assert stats["corrected"] == 1
    for values in (events[::2], events + [("path", ["a!"], "a")]):
        cases, _ = infer("Return current output.", caller, observed=values)
        assert not any(c["args"] == args for c in cases)
    cases, _ = infer("Return current output.", caller, observed=events, saved=[dict(examples=samples)])
    assert not any(c["args"] == args for c in cases)
    cases, _ = infer("Return current output.", caller + " Ignore failures.", observed=events)
    assert not cases


def test_state_lengths_join_list_events_without_guessing_unknown_prefixes():
    events = [("path", [[3]], ["a", "b"]), ("path", [[3, 1]], ["b"])]
    cases, _ = infer("Return queue.", "Calls path. Report queue length after each step.", observed=events)
    assert row("summary", [[3, 1]], [2, 1]) in cases
    cases, _ = infer("Return text.", "Uses path. Report text length after each action.",
                     observed=[("path", ["x"], "🚲")])
    assert not cases


def test_partition_preserves_all_elements_without_prescribing_boundaries():
    rule = "Split items into consecutive chunks. Return lists of items."
    observed = [("path", [[2, 4, 6]], [[2], [4, 6]])]
    lost = row("path", [[2, 3, 3]], [[2], [3]])
    valid = row("path", [[2, 3, 3, 1]], [[2, 3], [3, 1]])
    cases, stats = infer(rule, "Other.", params="items", observed=observed, samples=[lost, valid])
    assert lost not in cases and valid in cases and stats["refuted"] == 1
    for option in (dict(rule=rule + " Discard odd items."), dict(rule=rule, saved=[dict(examples=[lost])]),
                   dict(rule=rule, names={"path": {"different.py"}})):
        cases, _ = infer(**option, caller="Other.", params="items", observed=observed, samples=[lost])
        assert lost in cases


def test_remaining_capacity_uses_only_confirmed_groups_and_explicit_limit():
    args = [[4, 2, 3], 6]
    rule = "Sort sizes into bins with capacity limit cap. Return arrays of sizes."
    caller = "Uses path. Return maximum unused capacity over all bins."
    facts = [("path", args, [[4], [2, 3]])]
    cases, _ = infer(rule, caller, params="sizes,cap", observed=facts)
    assert row("summary", args, 2) in cases
    for ambiguous in (rule.replace("cap.", "other."), rule + " Include overhead."):
        cases, _ = infer(ambiguous, caller, params="sizes,cap", observed=facts)
        assert not cases


def test_squared_residual_excludes_last_group_and_abstains_on_ambiguous_text():
    rule = "Place strings in rows with width at most limit."
    caller = "Uses path. Sum squared unused width across all except the last row."
    args = [["one", "a", "x"], 4]
    expected = row("summary", args, 10)
    for data, ok in [(["one", "a", "x"], True), (["one", "👋", "x"], False), (["\t", "x"], False)]:
        facts = [("path", args, data)]
        cases, _ = infer(rule, caller, params="values,limit", observed=facts)
        assert (expected in cases) == ok
