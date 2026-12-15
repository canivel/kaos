import json

import pytest

from kaos.harness.factory_result import describe, status


def test_preview_reports_skips_controls_and_safe_status():
    docs = {
        "README.md": "# Pond\n\nA co-op game.\n\n## Controls\n\n|Action|Key|\n|---|---|\n|Jump|Space|\n",
        "package.json": json.dumps(
            {"scripts": {"start": "node server/index.js"}, "dependencies": {"ws": "^8.18.0"}}
        ),
        "public/index.html": "play",
        "server/index.js": "server",
    }
    run = dict(state="review", files=list(docs), simple={"generated_test": True})
    info = describe(docs, run, "SKIP live server: ws not installed\nOK\n")
    assert info["title"] == "Pond" and info["game"] and info["description"] == "A co-op game."
    assert info["controls"] == [["Jump", "Space"]]
    assert info["runtime"] == "node-ws"
    assert status(dict(run, result=info)) == dict(
        files_changed=4, preview="node-ws", skipped_checks=1, applied=False, generated_test=True
    )


@pytest.mark.parametrize(
    "script",
    ["node server.js && another", "npm start", "node ../server.js", "node server.js --arg"],
)
def test_preview_never_executes_package_commands(script):
    docs = {
        "package.json": json.dumps({"scripts": {"start": script}}),
        "server.js": "",
        "index.html": "hello",
    }
    assert describe(docs, dict(files=list(docs)), "")["runtime"] == "none"


def test_display_activity_excludes_code_and_command_arguments():
    from kaos.harness.factory import _activity

    assert (
        _activity({"kind": "edit", "input": {"path": "game.js", "content": "private"}})
        == "Edit game.js"
    )
    assert "private" not in _activity(
        {"kind": "execute", "title": "private", "input": {"command": "private"}}
    )


@pytest.mark.parametrize("version", ["8.2.0", "~8.5.0", "^8.24.0", "file:local", "latest"])
def test_server_preview_rejects_incompatible_dependencies(version):
    docs = {
        "package.json": json.dumps(
            {"scripts": {"start": "node server.js"}, "dependencies": {"ws": version}}
        ),
        "server.js": "server",
        "public/index.html": "play",
    }
    assert describe(docs, dict(files=list(docs)), "")["runtime"] == "none"
