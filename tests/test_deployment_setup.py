"""Private setup protocol. No network credentials or writes in these tests."""

import base64
from types import SimpleNamespace

import pytest

from kaos.harness import deployment_setup as setup
from kaos.harness.actions_delivery import DeliveryError
from kaos.ui.releases import Releases

MAIN, NEW, SRC = "1" * 40, "2" * 40, "3" * 40
CI = b"on: {push: {branches: [release]}}\njobs: {}"


class Repository:
    def __init__(self):
        self.protected = False
        self.private = True
        self.admin = True
        self.refs = dict(main=MAIN, release=SRC)
        self.env = set()
        self.files = {"CI.yml": CI}
        self.writes = []
        self.pr = []
        self.status = "success"

    def __call__(self, url, method="GET", data=None):
        assert url.startswith("repos/test/app")
        path = url.removeprefix("repos/test/app").lstrip("/").split("?")[0]
        if method != "GET":
            self.writes.append((method, path))
        if not path:
            return dict(
                private=self.private,
                id=75,
                full_name="test/app",
                default_branch="main",
                archived=False,
                permissions=dict(push=True, admin=self.admin),
            )
        if path == "branches":
            return [
                dict(name=k, commit=dict(sha=v), protected=self.protected)
                for k, v in self.refs.items()
            ]
        if path == "actions/workflows":
            return dict(
                workflows=[dict(path=".github/workflows/" + f, state="active") for f in self.files]
            )
        if path == "actions/runs":
            return dict(
                workflow_runs=[
                    dict(
                        head_sha=SRC,
                        head_branch="release",
                        event="push",
                        id=9,
                        path=".github/workflows/CI.yml",
                        conclusion=self.status,
                        status="completed",
                    )
                ]
            )
        if path == "environments":
            return dict(environments=[dict(name=s) for s in self.env])
        if path.startswith("environments/"):
            name = path.split("/")[1]
            if method == "PUT":
                assert (
                    name not in self.env
                    and data["deployment_branch_policy"]["custom_branch_policies"]
                )
                self.env.add(name)
            if method == "POST":
                assert data == dict(name="main", type="branch")
            return dict(branch_policies=[dict(name="main", type="branch")])
        if path.startswith("git/trees/"):
            key = path.split("/")[-1]
            if key == "files":
                return dict(
                    truncated=False,
                    tree=[
                        dict(path=f, mode="100644", size=len(v), sha=f)
                        for f, v in self.files.items()
                    ],
                )
            name, sha = ("workflows", "files") if key == "cfg" else (".github", "cfg")
            return dict(truncated=False, tree=[dict(path=name, type="tree", sha=sha)])
        if path.startswith("git/blobs/"):
            return dict(content=base64.b64encode(self.files[path.split("/")[-1]]))
        if path.startswith("git/commits/"):
            return {"tree": {"sha": path.split("/")[-1]}}
        if path == "git/trees":
            self.proposal = data["tree"][0]
            assert self.proposal["path"].split("/")[-1] not in self.files
            return dict(sha="4" * 40)
        if path == "git/commits":
            return dict(sha=NEW)
        if path == "git/ref/heads/main":
            return dict(object=dict(sha=self.refs["main"]))
        if path == "git/refs/heads/main":
            assert not self.protected and data == dict(force=False, sha=NEW)
            self.refs["main"] = NEW
            self.files[self.proposal["path"].split("/")[-1]] = self.proposal["content"].encode()
            return dict(object=dict(sha=NEW))
        if path == "git/refs":
            name = data["ref"].removeprefix("refs/heads/")
            assert name not in self.refs
            self.refs[name] = data["sha"]
            return {}
        if path == "pulls":
            if method == "GET":
                return self.pr
            self.pr.append({"number": 15})
            return self.pr[0]
        raise AssertionError(path)


def scan(api):
    return setup.discover("test/app", api=api)


@pytest.mark.parametrize("partial", [False, True])
def test_install_and_rescan(partial):
    repo = Repository()
    if partial:
        repo.refs["prod"] = MAIN
        repo.env.add("staging")
        repo.files["kaos.yml"] = b"on: push"
    plan = scan(repo)
    assert plan["checks"][0]["state"] == "success"
    assert plan["create"] and not repo.writes
    assert plan["workflow"] == ("kaos-delivery.yml" if partial else "kaos.yml")
    setup.install(plan, lambda: True, api=repo)
    assert repo.files["CI.yml"] == CI
    assert all(repo.refs[s] == MAIN for s in setup.STAGES)
    assert len(repo.env) == 3
    repo.writes.clear()
    again = scan(repo)
    assert not (again["create"] or again["environments"] or again["branches"])
    setup.install(again, lambda: True, api=repo)
    assert not repo.writes


def test_protected_branch_requires_review():
    repo = Repository()
    repo.protected = True
    for _ in range(2):
        assert setup.install(scan(repo), lambda: True, api=repo) == dict(pr=15)
    assert repo.refs["main"] == MAIN and not repo.env and len(repo.pr) == 1


@pytest.mark.parametrize("case", ["private", "admin", "changed", "permission", "divergent", "main"])
def test_setup_rejects_drift(case):
    repo = Repository()
    plan = scan(repo)
    if case == "private":
        repo.private = False
    if case == "admin":
        repo.admin = False
    if case == "changed":
        repo.env.add("dev")
    if case == "main":
        repo.refs["main"] = NEW
    if case == "divergent":
        repo.refs.update(dev=SRC, prod=MAIN)
    with pytest.raises(DeliveryError):
        setup.install(plan, lambda: case != "permission", api=repo)
    assert not repo.writes


def test_setup_token_and_distinct_release_approval(tmp_path):
    repo = Repository()
    svc = Releases(
        SimpleNamespace(stopping=False, prefs=lambda: dict(mode="ask")),
        api=repo,
        home=tmp_path / "private",
    )

    def get(**d):
        return svc.command(str(tmp_path), d)

    token = get(action="release_scan", repo="test/app")["token"]
    with pytest.raises(DeliveryError):
        get(action="release_setup", token=token)
    with pytest.raises(DeliveryError):
        get(action="release_start", token=token, approved=True)
    assert not repo.writes
    get(action="release_setup", token=token, approved=True)
    with pytest.raises(DeliveryError):
        get(action="release_setup", token=token, approved=True)


def test_trigger_and_noncurrent_result():
    assert setup.watches({"push": {"branches": ["**", "!test/*"]}}, "release")
    assert not setup.watches({"push": {"branches": ["**", "!test/*"]}}, "test/a")
    assert not setup.watches({"push": {"tags": ["v*"]}}, "release")
    assert setup.analyze(b"invalid: [", "broken.yml", True, "release")["kind"] == "unrecognized"
    assert (
        setup.source_checks(
            lambda _: {"workflow_runs": []}, SRC, "release", [dict(file="a.yml", checks=True)]
        )[0]["state"]
        == "missing"
    )


@pytest.mark.parametrize("case", ["normal", "extra", "changed", "only", "red"])
def test_managed_config_change_is_narrow(case, monkeypatch):
    from kaos.harness import release_target

    repo = Repository()
    repo.refs.update(dict.fromkeys(setup.STAGES, MAIN))
    raw = setup.template().encode()
    conf = "a" * 40
    app = "b" * 40

    def api(url, method, data):
        path = url.split("test/app/")[-1]
        if path == "actions/workflows/kaos.yml":
            return dict(path=".github/workflows/kaos.yml", state="active")
        if path.startswith("contents/"):
            return dict(type="file", encoding="base64", content=base64.b64encode(raw), sha=conf)
        if path.startswith("git/ref/heads/"):
            return dict(object=dict(sha=repo.refs[path.split("/")[-1]]))
        if path.startswith("environments?"):
            return dict(environments=[dict(name=name) for name in setup.STAGES])
        if path.startswith("git/trees/"):

            def item(name, sha, kind="tree"):
                return dict(
                    path=name, sha=sha, type=kind, mode="100644" if kind == "blob" else "040000"
                )

            rows = {
                MAIN: [item("app", MAIN)],
                SRC: [item("app", MAIN if case == "only" else app), item(".github", "cfg")],
                "cfg": [item("workflows", "wf")],
                "wf": [item("kaos.yml", app if case == "changed" else conf, "blob")],
            }
            if case == "extra":
                rows["cfg"].append(item("actions", app))
            return dict(truncated=False, tree=rows[path.split("/")[-1]])
        return repo(url, method, data)

    monkeypatch.setattr(setup, "inventory", lambda *_: [dict(file="CI.yml", checks=True)])
    if case == "red":
        repo.status = "failure"
    if case == "normal":
        result = release_target.inspect("test/app", "release", api=api)
        assert result["checks"][0]["state"] == "success"
    else:
        with pytest.raises(DeliveryError):
            release_target.inspect("test/app", "release", api=api)
    assert not repo.writes
