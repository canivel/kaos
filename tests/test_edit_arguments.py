# ruff: noqa: F811
import pytest

from kaos.harness.delivery import Delivery
from kaos.harness.edit_arguments import exact_edit
from tests.test_delivery import setup, reply, _kaos_home, afs, repo  # noqa: F401

EDIT = dict(path="a.txt", old_string="one", new_string="new")


@pytest.mark.parametrize("form", [{"edit": EDIT}, {"edits": [EDIT]}, {"edit_file": EDIT}, EDIT])
def test_single_explicit_exact_edit(form):
    assert exact_edit(form) == EDIT
    assert exact_edit(form, target="a.txt") == EDIT
    assert exact_edit(form, target="other.txt") is None


@pytest.mark.parametrize(
    "bad",
    [
        {"edits": [EDIT, EDIT]},
        {"edits": []},
        {"edits": EDIT},
        {"edit": EDIT, "read": "b"},
        {"edit": {"edit": EDIT}},
        dict(EDIT, replace_all=True),
        dict(EDIT, replace_all=0),
        dict(EDIT, old_string=""),
        dict(EDIT, path=None),
        dict(EDIT, command="other"),
        dict(EDIT, edit="other.txt"),
        {"edit_file": dict(EDIT, new_string=None)},
    ],
)
def test_no_ambiguous_edits(bad):
    assert exact_edit(bad) is None
    assert exact_edit(bad, target="a.txt") is None


async def test_decoded_input_reaches_permission_check(afs, repo):
    session, _ = setup(afs, repo, [reply(calls=[("edit_file", {"edits": [EDIT]})]), reply("done")])
    seen = []

    async def deny(title, kind, detail, **kw):
        seen.append(detail)
        return False

    async with session:
        session._decide = deny
        await session.prompt(
            "change", delivery_plan=Delivery(milestones=True, calls=8, retention="balanced")
        )
    assert seen == [EDIT] and (repo / "a.txt").read_text() == "one\n"


async def test_decoded_edit_still_checks_exact_match(afs, repo):
    session, _ = setup(
        afs,
        repo,
        [
            reply(calls=[("edit_file", {"edit": EDIT})]),
            reply(calls=[("edit_file", {"edit": EDIT})]),
            reply("done"),
        ],
    )
    async with session:
        result = await session.prompt(
            "change", delivery_plan=Delivery(milestones=True, calls=8, retention="balanced")
        )
    assert result.tool_errors == 1 and (repo / "a.txt").read_text() == "new\n"


def test_only_fixed_destination_protocol_can_omit_path():
    changes = dict(old_string="one", new_string="new")
    for action in (changes, {"edit": changes}, dict(changes, edit_file="a.txt")):
        assert exact_edit(action) is None
        assert exact_edit(action, target="a.txt") == EDIT
    assert exact_edit(dict(changes, edit_file="b.txt"), target="a.txt") is None
    assert exact_edit(dict(EDIT, edit_file="a.txt"), target="a.txt") is None
