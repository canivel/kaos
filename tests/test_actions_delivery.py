"""Verify permissions, stage ordering, identity, and the contract with a read-only runner."""

import pytest

from kaos.harness.actions_delivery import DeliveryError, PrivateActions
from tests.test_git_delivery import make


PIN, BASE, HEAD = "a" * 40, "b" * 40, "c" * 40


REVERT = "d" * 40


class Host:
    """Emulate GitHub. A stage can finish only after the desktop advances its ref."""

    private = True
    attempt = 1
    failed = ""
    drift = False

    def __init__(self):
        self.refs = dict(main=PIN, dev=BASE, staging=BASE, prod=BASE)
        self.moves = []
        self.rollbacks = []
        self.writes = []
        self.ticket = ""
        self.artifact = ""

    def __call__(self, endpoint, method, data):
        route = endpoint.removeprefix("repos/team/site").lstrip("/")
        if not route:
            return dict(
                id=77,
                private=self.private,
                default_branch="main",
                full_name="team/site",
                archived=False,
            )
        if route.startswith("branches?"):
            return [dict(name=k, commit=dict(sha=v)) for k, v in self.refs.items()]
        if method != "GET":
            self.writes.append(route)
        if route.startswith("git/ref/heads/") and route.split("/")[-1] in self.refs:
            return dict(object=dict(sha=self.refs[route.split("/")[-1]]))
        if route == "git/commits/" + REVERT:
            return dict(tree=dict(sha=BASE), parents=[dict(sha=HEAD)])
        if route == "git/commits/" + BASE:
            return dict(tree=dict(sha=BASE))
        if route == "git/trees":
            self.artifact = data["tree"][0]["content"]
            return dict(sha="1" * 40)
        if route == "git/commits":
            if data["parents"] == [HEAD]:
                assert data["tree"] == BASE
                return dict(sha=REVERT)
            assert data["parents"] == [BASE]
            return dict(sha=HEAD)
        if route == "git/refs":
            return {}
        if route.startswith("git/ref/heads/kaos/"):
            return dict(object=dict(sha=HEAD))
        if route.endswith("dispatches"):
            self.ticket = data["inputs"]["ticket"]
            assert data["ref"] == "main"
            return {}
        run = dict(
            id=6,
            head_sha=PIN,
            head_branch="main",
            event="workflow_dispatch",
            run_attempt=self.attempt,
            display_title="Kaos delivery " + self.ticket,
            path=".github/workflows/kaos.yml",
            repository=dict(id=77),
            status="in_progress",
            conclusion=None,
        )
        if "runs?" in route:
            return dict(workflow_runs=[run])
        if route == "actions/runs/6":
            if len(self.moves) == 3:
                run.update(status="completed", conclusion="success")
            return run
        if route.endswith("/jobs"):
            stages = ["ci", "dev", "staging", "prod"][: 2 + len(self.moves)]
            jobs = []
            for key in stages:
                done = key == "ci" or key in self.moves
                jobs.append(
                    dict(
                        name=key,
                        conclusion="failure" if key == self.failed else "success" if done else None,
                        status="completed" if done else "in_progress",
                        steps=[dict(name="Verify candidate", conclusion="success")],
                    )
                )
            return dict(jobs=jobs)
        if route.startswith("git/refs/heads/"):
            k = route.split("/")[-1]
            if data.get("sha") == REVERT:
                assert method == "PATCH" and data["force"] is False and self.refs[k] == HEAD
                self.refs[k] = REVERT
                self.rollbacks.append(k)
                return dict(object=dict(sha=REVERT))
            assert method == "PATCH" and data == dict(sha=HEAD, force=False)
            self.moves.append(k)
            self.refs[k] = HEAD
            return dict(object=dict(sha=HEAD))
        raise AssertionError(route)


@pytest.mark.parametrize(
    "case",
    [
        "pass",
        "owner",
        "public",
        "pin",
        "rerun",
        "risk",
        "unknown",
        "ci",
        "staging",
        "probe",
        "revoked",
    ],
)
def test_private_release(tmp_path, case):
    host = Host()
    if case == "pin":
        host.refs["main"] = BASE
    if case == "public":
        host.private = False
    if case == "rerun":
        host.attempt = 2
    if case in ("ci", "staging"):
        host.failed = case
    pipeline, run, evidence = make(tmp_path, fail="staging" if case == "probe" else "")
    run["impact"]["assessment"].update(
        risk="material" if case == "risk" else "low",
        effect="unknown" if case == "unknown" else "none",
    )
    pipeline.publisher = PrivateActions(
        "team/site", 77, PIN, BASE, lambda *_: case != "owner", api=host
    )
    pipeline.deliver(run, lambda: not (case == "revoked" and "staging" in evidence))
    result = pipeline.status("demo")
    assert result["phase"] == ("complete" if case == "pass" else "blocked")
    if case in ("owner", "public", "pin", "risk", "unknown"):
        assert not host.writes
    if case == "pass":
        assert host.moves == evidence == ["dev", "staging", "prod"]
        assert host.artifact == "new" and result["actions"]["confirmed"] == host.moves
    elif case in ("probe", "revoked", "staging"):
        assert host.moves == ["dev"] and host.refs["prod"] == BASE
        assert host.rollbacks == ["dev"] and result["actions"]["restored"] == dict(dev=REVERT)
    else:
        assert not host.moves


def test_no_hidden_shell_or_invalid_target():
    with pytest.raises(DeliveryError):
        PrivateActions("team/site?other", 77, PIN, BASE, lambda *_: True)


def test_environment_outside_first_page_is_still_verified():
    host = Host()

    def paginated(endpoint, method, data):
        if endpoint.endswith("branches?per_page=100"):
            return [dict(name="main", commit=dict(sha=PIN))]
        if "/git/ref/heads/" in endpoint:
            return dict(object=dict(sha=host.refs[endpoint.split("/")[-1]]))
        return host(endpoint, method, data)

    target = PrivateActions("team/site", 77, PIN, BASE, lambda *_: True, api=paginated)
    target.guard()
    host.refs["prod"] = HEAD
    with pytest.raises(DeliveryError, match="branches changed"):
        target.guard()
    assert not host.writes
