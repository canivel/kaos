"""The built-in agent's newer tools: git, the task list, web fetch and search.

Nothing here touches the internet: web tests inject the opener and the
resolver, or talk to a server on 127.0.0.1 started by the test itself."""
import email.message
import http.server
import io
import socket
import subprocess
import threading
import urllib.error
import urllib.request

import pytest

from kaos.harness import tools as toolsmod
from kaos.harness import web
from kaos.harness.tools import WorkspaceTools, build_registry, tool_definitions, tool_kind
from kaos.harness.workspace import Workspace, WorkspaceError


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))
    for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"),
                 ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
        monkeypatch.setenv(k, v)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.txt").write_text("one\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run("git add -A && git commit -qm init", shell=True, cwd=root, check=True)
    return root


def log(repo) -> list[str]:
    return subprocess.run(["git", "-C", str(repo), "log", "--format=%s"],
                          capture_output=True, text=True).stdout.split("\n")[:-1]


# ── registration and classes ────────────────────────────────────────


def test_web_search_is_on_until_a_person_switches_it_off(repo, tmp_path, monkeypatch):
    from kaos import Kaos
    afs = Kaos(str(tmp_path / "k.db"))

    def names():
        return [t["function"]["name"]
                for t in build_registry(afs, Workspace(repo, sandbox="none")).list_tools()]
    monkeypatch.delenv("KAOS_WEB_SEARCH", raising=False)
    assert "web_fetch" in names() and "web_search" in names()
    monkeypatch.setenv("KAOS_WEB_SEARCH", "0")
    assert "web_fetch" in names() and "web_search" not in names()


def test_kaos_yaml_can_switch_web_search_off(tmp_path, monkeypatch):
    from kaos.cli.harness import load_config
    monkeypatch.delenv("KAOS_WEB_SEARCH", raising=False)
    cfg = tmp_path / "kaos.yaml"
    cfg.write_text("harness:\n  web_search: true\n")
    load_config(str(cfg))
    assert toolsmod.web_search_enabled()
    cfg.write_text("harness:\n  web_search: false\n")
    load_config(str(cfg))
    assert not toolsmod.web_search_enabled()
    monkeypatch.delenv("KAOS_WEB_SEARCH", raising=False)


def test_every_tool_is_registered_and_in_exactly_one_class(repo, tmp_path, monkeypatch):
    from kaos import Kaos
    monkeypatch.setenv("KAOS_WEB_SEARCH", "1")
    afs = Kaos(str(tmp_path / "k.db"))
    reg = build_registry(afs, Workspace(repo, sandbox="none"), remote=True)
    # `diagnostics` is only added for a conversation that has a language server
    assert "diagnostics" not in [t["function"]["name"] for t in reg.list_tools()]
    reg.register(toolsmod.diagnostics_tool(reg.workspace_tools))
    names = [t["function"]["name"] for t in reg.list_tools()]
    classes = [toolsmod.READ_TOOLS, toolsmod.WRITE_TOOLS, toolsmod.EXEC_TOOLS,
               toolsmod.NETWORK_TOOLS, toolsmod.PLAN_TOOLS, toolsmod.REMOTE_TOOLS]
    from kaos.harness import remote
    assert toolsmod.REMOTE_TOOLS == remote.REMOTE_TOOLS
    assert sorted(names) == sorted(set().union(*classes))
    for n in names:
        assert sum(n in c for c in classes) == 1, n
    assert toolsmod.NETWORK_TOOLS == {"web_fetch", "web_search"}
    assert toolsmod.PLAN_TOOLS == {"todo_write", "todo_read"}
    assert {"bash_output", "git_status", "git_diff"} <= toolsmod.READ_TOOLS
    assert {"bash", "bash_stop", "git_commit", "git_branch"} <= toolsmod.EXEC_TOOLS
    plain = [t["function"]["name"]
             for t in build_registry(afs, Workspace(repo, sandbox="none")).list_tools()]
    assert not any("push" in n or "pull" in n or n == "github" for n in plain)
    kinds = {n: tool_kind(n) for n in names}
    assert kinds["grep"] == "search" and kinds["git_diff"] == "read"
    assert kinds["diagnostics"] == "read"
    assert kinds["edit_file"] == "edit" and kinds["git_commit"] == "execute"
    assert kinds["web_search"] == "fetch" and kinds["todo_write"] == "think"
    assert tool_kind("mcp__x__y") == "other"
    # the task list is reachable from the registry, for a UI
    reg.get("todo_write").handler(items=[{"text": "x", "status": "pending"}])
    assert reg.workspace_tools.todos == [{"text": "x", "status": "pending"}]
    for t in reg.list_tools():
        assert len(t["function"]["description"]) < 330
    afs.close()


def test_tool_definitions_keep_the_given_tools_object(repo):
    t = WorkspaceTools(Workspace(repo, sandbox="none"))
    defs = {d.name: d for d in tool_definitions(t.ws, t)}
    defs["todo_write"].handler(items=["plan"])
    assert t.todos == [{"text": "plan", "status": "pending"}]


# ── git ─────────────────────────────────────────────────────────────


def test_git_status_and_diff(repo):
    t = WorkspaceTools(Workspace(repo, sandbox="none"))
    assert "[clean: nothing to commit]" in t.git_status()
    assert t.git_diff().startswith("[no unstaged changes")
    (repo / "a.txt").write_text("two\n")
    (repo / "new.txt").write_text("n\n")
    status = t.git_status()
    assert " M a.txt" in status and "?? new.txt" in status and "clean" not in status
    assert "+two" in t.git_diff() and "+two" in t.git_diff(path="a.txt")
    assert t.git_diff(staged=True) == "[no staged changes]"
    with pytest.raises(WorkspaceError, match="escapes"):
        t.git_diff(path="../elsewhere")


def test_git_commit_stages_tracked_changes_or_the_named_paths(repo):
    t = WorkspaceTools(Workspace(repo, sandbox="none"))
    (repo / "a.txt").write_text("two\n")
    (repo / "new.txt").write_text("n\n")
    out = t.git_commit("change a")
    assert "change a" in out and log(repo)[0] == "change a"
    assert "?? new.txt" in t.git_status()                       # new files are not swept in
    with pytest.raises(WorkspaceError, match=r"Nothing to commit.*new\.txt.*paths"):
        t.git_commit("nothing")
    t.git_commit("add new; it's \"quoted\" $HOME `x`", paths=["new.txt"])
    assert log(repo)[0] == "add new; it's \"quoted\" $HOME `x`"  # the message is not shell
    with pytest.raises(WorkspaceError, match="Nothing to commit: no changes are staged.$"):
        t.git_commit("again", paths=["new.txt"])
    with pytest.raises(WorkspaceError, match="message is empty"):
        t.git_commit("  ")
    with pytest.raises(WorkspaceError, match="escapes"):
        t.git_commit("x", paths=["../outside"])
    assert len(log(repo)) == 3


def test_git_commit_runs_hooks_and_says_so_when_one_refuses(repo):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho 'lint failed'\nexit 1\n")
    hook.chmod(0o755)
    t = WorkspaceTools(Workspace(repo, sandbox="none"))
    (repo / "a.txt").write_text("two\n")
    out = t.git_commit("blocked")
    assert "lint failed" in out and "[not committed:" in out
    assert log(repo) == ["init"]
    import inspect
    assert "--no-verify" not in inspect.getsource(WorkspaceTools.git_commit).replace(
        "never --no-verify", "")


def test_git_branch_creates_and_switches(repo):
    t = WorkspaceTools(Workspace(repo, sandbox="none"))
    t.git_branch("fix/login-timeout")
    head = subprocess.run(["git", "-C", str(repo), "branch", "--show-current"],
                          capture_output=True, text=True).stdout.strip()
    assert head == "fix/login-timeout"
    with pytest.raises(WorkspaceError, match="already exists"):
        t.git_branch("fix/login-timeout")
    for bad in ("", "has space", "-D", "a..b"):
        with pytest.raises(WorkspaceError, match="not a valid branch name"):
            t.git_branch(bad)


def test_git_tools_outside_a_repository_say_what_to_do(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    t = WorkspaceTools(Workspace(plain, sandbox="none"))
    for call in (t.git_status, t.git_diff, lambda: t.git_commit("x"),
                 lambda: t.git_branch("b")):
        with pytest.raises(WorkspaceError, match="not a git repository. Run `git init`"):
            call()


def test_git_commit_works_inside_the_sandbox(repo, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    ws = Workspace(repo)
    if ws.sandbox == "none":
        pytest.skip("no sandbox mechanism on this machine")
    t = WorkspaceTools(ws)
    (repo / "a.txt").write_text("two\n")
    t.git_branch("work")
    assert "sandboxed" in t.git_commit("sandboxed")
    assert log(repo)[0] == "sandboxed" and "clean" in t.git_status()


# ── task list ───────────────────────────────────────────────────────


def test_todo_list_is_kept_rendered_and_validated(repo):
    t = WorkspaceTools(Workspace(repo, sandbox="none"))
    assert t.todo_read() == "[the task list is empty]"
    held = t.todos                                      # what a UI would hold on to
    out = t.todo_write([{"text": "Write the  test", "status": "done"},
                        {"text": "Fix the bug", "status": "in_progress"},
                        {"text": "Update docs"}, "Tell the user"])
    assert out == ("[x] Write the test\n[~] Fix the bug\n[ ] Update docs\n"
                   "[ ] Tell the user\n(1 of 4 done)")
    assert t.todo_read() == out
    assert held is t.todos and [x["status"] for x in held] == [
        "done", "in_progress", "pending", "pending"]
    assert t.todo_write([{"text": "a", "status": "completed"}]) == "[x] a\n(1 of 1 done)"
    with pytest.raises(WorkspaceError, match="Use one of: pending, in_progress, done"):
        t.todo_write([{"text": "a", "status": "blocked"}])
    with pytest.raises(WorkspaceError, match="Task 2 has no text"):
        t.todo_write([{"text": "a"}, {"status": "done"}])
    with pytest.raises(WorkspaceError, match="must be a list"):
        t.todo_write("do things")
    with pytest.raises(WorkspaceError, match="At most 100"):
        t.todo_write(["x"] * 101)
    assert t.todos == [{"text": "a", "status": "done"}]  # a refused write changes nothing
    assert t.todo_write([]) == "[the task list is empty]"


# ── web: fakes ──────────────────────────────────────────────────────


def public(host, port, **kw):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, ctype="text/html; charset=utf-8", url=None):
        super().__init__(body)
        self.headers = email.message.Message()
        if ctype:
            self.headers["Content-Type"] = ctype
        self.url = url


class FakeOpener:
    def __init__(self, body=b"", ctype="text/html; charset=utf-8", error=None, final=None):
        self.body, self.ctype, self.error, self.final = body, ctype, error, final
        self.requests = []

    def open(self, req, timeout=None):
        self.requests.append(req)
        if self.error:
            raise self.error
        return FakeResponse(self.body, self.ctype, self.final or req.full_url)


PAGE = b"""<!doctype html><html><head><title>Install  guide</title>
<style>p{color:red}</style><script>var secret = 1;</script></head><body>
<nav><a href="/">Home</a></nav>
<h1>Install</h1><p>Run   the <b>installer</b>, then read
<a href="/docs/next?a=1&amp;b=2">the next page</a>.</p>
<ul><li>one</li><li>two &amp; three</li></ul>
<pre>  pip install x
    --upgrade</pre><a href="#top"></a><a href="javascript:void(0)">x</a>
</body></html>"""


# ── web_fetch ───────────────────────────────────────────────────────


def test_fetch_turns_html_into_readable_text():
    out = web.fetch("https://example.com/guide", opener=FakeOpener(PAGE), resolve=public)
    assert out.startswith("https://example.com/guide\n\n# Install guide\n")
    assert "# Install\n" in out
    assert "Run the installer, then read [the next page](https://example.com/docs/next?a=1&b=2)." \
        in out
    assert "- one\n" in out and "- two & three\n" in out
    assert "  pip install x\n    --upgrade" in out              # code keeps its indentation
    assert "secret" not in out and "color:red" not in out and "Home" not in out
    assert "javascript" not in out


def test_fetch_caps_size_and_passes_plain_text_through():
    big = b"<html><body><p>" + b"word " * 20_000 + b"</p></body></html>"
    out = web.fetch("https://example.com/", max_chars=1000, opener=FakeOpener(big),
                    resolve=public)
    assert "[page cut at 1000 of" in out and len(out) < 1200
    js = web.fetch("https://example.com/x.json", resolve=public,
                   opener=FakeOpener(b'{"a": "<b>"}', "application/json"))
    assert js.endswith('{"a": "<b>"}')
    binary = web.fetch("https://example.com/x.zip", resolve=public,
                       opener=FakeOpener(b"PK", "application/zip"))
    assert binary.startswith("Could not fetch") and "curl -O" in binary and "\n" not in binary
    op = FakeOpener(PAGE)
    assert "# Install" in web.fetch("example.com/guide", opener=op, resolve=public)
    assert op.requests[0].full_url == "https://example.com/guide"   # a bare host gets https


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.com/x", "gopher://example.com", "data:text/plain,hi",
    "http://127.0.0.1/", "http://localhost:8080/admin", "http://[::1]/", "http://0.0.0.0/",
    "http://10.0.0.5/", "http://192.168.1.1/", "http://172.16.0.1/",
    "http://169.254.169.254/latest/meta-data/", "http://[fe80::1]/",
    "http://[::ffff:127.0.0.1]/", "http://2130706433/", "http://0x7f.1/",
    "http://100.64.0.1/", "http://user:pw@example.com/", "http:///nohost", "",
])
def test_fetch_refuses_local_private_and_non_http_addresses(url):
    op = FakeOpener(b"<p>should never be read</p>")
    out = web.fetch(url, opener=op)                     # the real resolver: no fakes here
    assert out.startswith("Could not fetch"), out
    assert op.requests == [] and "\n" not in out


def test_fetch_checks_every_address_a_name_resolves_to():
    def mixed(host, port, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", port))]
    op = FakeOpener(PAGE)
    out = web.fetch("https://rebind.example/", opener=op, resolve=mixed)
    assert "local or private address (10.1.2.3)" in out and op.requests == []

    def nowhere(host, port, **kw):
        raise socket.gaierror("no such host")
    assert "could not find the host" in web.fetch("https://nope.example/", opener=op,
                                                  resolve=nowhere)


def test_fetch_failures_are_one_clear_line():
    for err, text in (
            (urllib.error.HTTPError("u", 404, "Not Found", None, None), "answered 404 Not Found"),
            (urllib.error.URLError("refused"), "could not connect"),
            (TimeoutError(), "took too long"),
            (RuntimeError("boom"), "RuntimeError: boom")):
        out = web.fetch("https://example.com/", opener=FakeOpener(error=err), resolve=public)
        assert out.startswith("Could not fetch https://example.com/: ") and text in out
        assert "\n" not in out


@pytest.fixture
def local_server():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/page")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html><body><h2>Local page</h2></body></html>")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def test_the_real_opener_refuses_a_local_server_and_rechecks_redirects(local_server):
    # as shipped: refused before a byte is sent
    assert "local or private address" in web.fetch(local_server + "/page")
    # even when the first check is fooled, the connection itself is checked
    out = web.fetch(local_server + "/page", resolve=public)
    assert out.startswith("Could not fetch") and "local or private" in out
    # a plain opener gets the first hop through; the redirect is still vetted
    plain = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                        web.CheckedRedirects())
    assert "## Local page" in web.fetch(local_server + "/page", opener=plain, resolve=public)
    out = web.fetch(local_server + "/redirect", opener=plain, resolve=public)
    assert out.startswith("Could not fetch") and "local or private address (127.0.0.1)" in out


def test_real_opener_ignores_proxy_settings(monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:9")
    handlers = web.build_opener().handlers
    proxies = [h for h in handlers if isinstance(h, urllib.request.ProxyHandler)]
    assert all(not getattr(h, "proxies", None) for h in proxies)


# ── web_search ──────────────────────────────────────────────────────

RESULTS = b"""<html><body><div class="results">
<div class="result results_links web-result"><h2 class="result__title">
<a rel="nofollow" class="result__a"
 href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2Flibrary%2Fasyncio.html&amp;rut=abc">
asyncio &mdash; <b>Asynchronous</b> I/O</a></h2>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=x">asyncio is a library to write
 <b>concurrent</b> code.</a></div>
<div class="result result--ad"><a class="result__a"
 href="https://duckduckgo.com/y.js?ad_provider=x">Buy things</a></div>
<div class="result"><a class="result__a" href="https://realpython.com/async-io-python/">Async IO
 in Python</a><div class="result__snippet">A walkthrough.</div></div>
<div class="result"><a class="result__a" href="https://example.org/third">Third</a></div>
</div></body></html>"""


def test_search_returns_title_url_snippet_lines():
    op = FakeOpener(RESULTS)
    out = web.search("python  asyncio", opener=op, resolve=public)
    assert out == (
        "1. asyncio — Asynchronous I/O\n"
        "   https://docs.python.org/3/library/asyncio.html\n"
        "   asyncio is a library to write concurrent code.\n"
        "2. Async IO in Python\n"
        "   https://realpython.com/async-io-python/\n"
        "   A walkthrough.\n"
        "3. Third\n"
        "   https://example.org/third")
    sent = op.requests[0]
    assert sent.full_url == "https://html.duckduckgo.com/html/" and sent.get_method() == "POST"
    assert sent.data == b"q=python+asyncio"
    assert web.search("python", max_results=1, opener=op, resolve=public).count("\n") == 2


def test_search_never_raises_and_says_what_to_do():
    for err in (urllib.error.URLError("down"), TimeoutError(), ValueError("odd")):
        out = web.search("x", opener=FakeOpener(error=err), resolve=public)
        assert out.startswith("Search failed: ") and "web_fetch" in out and "\n" not in out
    assert web.search("  ", opener=FakeOpener(RESULTS), resolve=public).startswith(
        "Search failed: the query is empty")
    assert web.search("zzz", opener=FakeOpener(b"<html></html>"), resolve=public) == \
        "No results for 'zzz'. Try fewer or different words."
    blocked = web.search("x", opener=FakeOpener(b"<div class='anomaly-modal'>"), resolve=public)
    assert blocked.startswith("Search failed: the search service is asking for a human check")


def test_web_tools_on_the_tools_object(repo, monkeypatch):
    t = WorkspaceTools(Workspace(repo, sandbox="none"), opener=FakeOpener(RESULTS))
    assert t.web_fetch("http://127.0.0.1:1/").startswith("Could not fetch")
    assert t._opener.requests == []
    monkeypatch.setattr(web, "resolve_public", lambda host, port, resolve=None: [])  # no DNS
    assert t.web_search("anything").startswith("1. asyncio")
    off = WorkspaceTools(Workspace(repo, sandbox="none", network=False),
                         opener=FakeOpener(RESULTS))
    assert "network is switched off" in off.web_fetch("https://example.com/")
    assert "network is switched off" in off.web_search("x")
    assert off._opener.requests == []


def test_shell_distinguishes_silent_success_from_failure_and_interruption(repo, monkeypatch):
    from kaos.harness.workspace import CommandResult

    tools = WorkspaceTools(Workspace(repo, sandbox="none"))
    results = iter([CommandResult(0, ""), CommandResult(1, ""), CommandResult(0, "done"),
                    CommandResult(0, "", interrupted=True), CommandResult(0, "", timed_out=True)])
    monkeypatch.setattr(tools.ws, "run", lambda *a, **kw: next(results))
    assert tools.bash("silent") == "[exit code 0, no output]"
    assert "exit code 1" in tools.bash("failed")
    assert tools.bash("ordinary") == "done"
    assert "exit code 0" not in tools.bash("interrupted")
    assert "timed out" in tools.bash("timeout")
