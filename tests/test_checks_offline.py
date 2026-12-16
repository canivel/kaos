"""Reading the reviewed version must not fetch missing blobs in a partial clone."""

import subprocess

import pytest

from kaos.harness import shared


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          check=True, text=True).stdout.strip()


def test_partial_review_stays_local_until_explicit_fetch(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    monkeypatch.delenv("GIT_NO_LAZY_FETCH", raising=False)
    source = tmp_path / "original"
    repo = tmp_path / "partial"
    git(tmp_path, "init", "-q", "-b", "main", str(source))
    git(source, "config", "uploadpack.allowFilter", "true")
    parent = shared.team_dir(source) / "memory" / "2026-12"
    parent.mkdir(parents=True)
    for name in ("one", "two"):
        (parent / f"{name}.json").write_text('{"name":"' + name + '"}')
    git(source, "add", ".")
    git(source, "-c", "user.name=test", "-c", "user.email=t@example.org", "commit", "-qm", "fixture")
    git(tmp_path, "clone", "--no-checkout", "--filter=blob:none", "-q", source.as_uri(), str(repo))

    def missing():
        return [line[1:] for line in git(repo, "rev-list", "--objects", "--missing=print",
                                        "--all").splitlines() if line.startswith("?")]

    blobs = missing()
    if not blobs:
        pytest.skip("Git did not create a partial clone")
    assert len(blobs) == 2
    git(repo, "cat-file", "-p", blobs[0])  # Simulate one cached definition.
    assert missing() == [blobs[1]]
    sizes = {}
    entries = shared.reviewed_paths(repo, sizes=sizes)
    assert missing() == [blobs[1]]
    assert not entries and not sizes
    git(repo, "cat-file", "-p", blobs[1])
    assert len(shared.reviewed_paths(repo, sizes=sizes)) == len(sizes) == 2
