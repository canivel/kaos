"""Codex CLI and Gemini CLI as plain models.

Like ``ClaudeCodeProvider``: the vendor's own program runs as a subprocess and
keeps its own login, and KAOS never reads a credential. The CLI gets KAOS's
system prompt in place of its own, runs in an empty directory, and answers
with one JSON object, ``{text, tool_calls: [{name, arguments}]}``, that the
caller executes. Nothing is parsed out of free text unless the installed CLI
is too old for this (see ``_structured``), in which case the ``<tool_call>``
text protocol is kept.

A CLI used as a model must not act by itself, or its actions would skip the
caller's permissions, journal and sandbox. What each CLI allows (checked
against codex-cli 0.160.0 and gemini 0.72.0):

- **Codex** (``codex exec --json --output-schema``): the reply is checked
  against the schema by the service. The user's ``config.toml`` is not loaded
  (no MCP servers, plugins, hooks or ``notify`` program), nor rules, project
  instructions, skills or the environment block; every tool feature the CLI
  lists is switched off, in its read-only sandbox with approvals off.
  A model's catalog entry can force the ``exec`` and sub-agent tools on
  whatever the features say, so the CLI's own catalog (``codex debug
  models``) is handed back with those switches off (``model_catalog_json``).
  The request then carries no tools at all. Two gaps remain. If the catalog
  cannot be read or the CLI refuses it, those tools are offered again; with
  the code-mode host disabled and an ephemeral session they fail when called,
  and the attempt is counted (``own_tool_attempts``). And
  ``$CODEX_HOME/AGENTS.md`` (the person's own global notes) has no off
  switch, so the model still sees it. ``KAOS_CODEX_USER_CONFIG=1`` loads the
  person's ``config.toml`` after all (for a custom model provider).
- **Gemini** (``gemini -p --output-format json``): there is no schema flag,
  so the JSON reply is asked for in the system prompt and checked here; a
  reply that is not that JSON is read as text. A deny-all policy file removes
  every tool from the request, extensions and MCP servers are off, and
  ``GEMINI_SYSTEM_MD`` replaces the system prompt. ``~/.gemini/GEMINI.md``
  (the person's own global notes) may still be loaded.

No SDK is used and no HTTP call is made here — only the user's CLI.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile

from kaos.harness import hostos
from kaos.router.providers import (
    ClaudeCodeProvider,
    LLMChoice,
    LLMMessage,
    LLMProvider,
    LLMResponse,
    LLMUsage,
    parse_tool_response,
    serialize_conversation,
)

logger = logging.getLogger(__name__)

_RULE = ("\n\nYou are being used as a model only. Do NOT use any tool of your own (no shell, "
         "no file reads, no web). Reply with text, and request actions only with the "
         "<tool_call> format described above.\n")

# What the model must send back. Codex passes this to the service in strict
# mode, which wants every object closed and every property required, so a
# call's arguments travel as one JSON-encoded string.
REPLY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "text": {"type": "string"},
        "tool_calls": {"type": "array", "items": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "name": {"type": "string"},
                "arguments": {"type": "string", "description":
                              "The tool's arguments: one JSON object, encoded as a string"}},
            "required": ["name", "arguments"]}},
    },
    "required": ["text", "tool_calls"],
}

_HELP: dict[tuple, str] = {}


def _cli_text(exe: str, *args: str) -> str:
    """What ``exe args`` prints, read once per process: it says which flags exist."""
    key = (exe, *args)
    if key not in _HELP:
        try:
            done = subprocess.run([exe, *args], capture_output=True, text=True, timeout=20,
                                  stdin=subprocess.DEVNULL)
            _HELP[key] = done.stdout if done.returncode == 0 else ""
        except Exception:  # noqa: BLE001
            _HELP[key] = ""
    return _HELP[key]


def system_text(messages: list[dict], tools: list[dict] | None, arguments_as: str) -> str:
    """KAOS's system prompt for a CLI used as a model, with the tools described."""
    parts = [str(m.get("content") or "") for m in messages if m.get("role") == "system"]
    parts.append(
        "Notes about how you are run. You are used as a model only. Any working directory, "
        "platform, date, sandbox or session details that appear outside these instructions "
        "describe the host program, not your workspace: ignore them. You have no functions "
        "of your own. If the host program shows you functions such as `exec`, `wait`, "
        "`spawn_agent`, `request_user_input`, a shell, file access or web search, they are "
        "switched off: calling one fails and wastes the turn. Never call a function; "
        "answer directly with your reply.")
    if tools:
        lines = []
        for t in tools:
            fn = t.get("function", {})
            lines.append(f"- {fn.get('name', '')}: {fn.get('description', '')}\n"
                         f"  parameters (JSON Schema): {json.dumps(fn.get('parameters', {}))}")
        first = tools[0].get("function", {}).get("name", "tool")
        example = ('"{\\"key\\": \\"value\\"}"' if arguments_as == "string"
                   else '{"key": "value"}')
        shape = ("one JSON object encoded as a string" if arguments_as == "string"
                 else "a JSON object")
        parts.append(
            "HOW YOU USE TOOLS (read carefully)\n"
            "The tools listed below are real and available to you, but they are not "
            "functions you can call directly (and they are not the host program's "
            "functions either). Every reply you give is exactly one JSON "
            "object with two fields and nothing around it (no prose, no code fence):\n"
            '  {"text": "...", "tool_calls": [{"name": "' + first + '", "arguments": '
            + example + "}]}\n"
            f"To use a tool, list it in `tool_calls`; `arguments` is {shape} that follows "
            "the tool's parameters. The system then runs every call you listed, in order, "
            "and gives you the results in the next message as [TOOL RESULT] blocks. List "
            "several calls at once when they do not depend on each other.\n"
            "`text` is what you say to the person; it may be empty while you work. "
            "Leave `tool_calls` empty only when the task is finished or you need "
            "an answer from the person; `text` is then your final message.\n\n"
            "TOOLS\n" + "\n".join(lines))
    return "\n\n".join(p for p in parts if p) or "You are a helpful assistant."


def _json_object(text: str) -> dict | None:
    """The JSON object a reply consists of, with or without a code fence."""
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[A-Za-z]*\s*|\s*```$", "", s).strip()
    if not s.startswith("{"):
        return None
    try:
        obj = json.loads(s)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def reply_from(text: str, usage: LLMUsage | None, want_tools: bool) -> LLMResponse:
    """Turn the model's reply into an ``LLMResponse``. A reply that is not the
    agreed JSON object is read as text (and for ``<tool_call>`` blocks)."""
    reply = _json_object(text) if want_tools else None
    if reply is None or ("tool_calls" not in reply and "text" not in reply):
        response = parse_tool_response(text)
        response.usage = usage
        return response
    calls = []
    for tc in reply.get("tool_calls") or []:
        if not isinstance(tc, dict) or not tc.get("name"):
            continue
        args = tc.get("arguments")
        if isinstance(args, str):
            raw = args
            try:
                args = json.loads(raw) if raw.strip() else {}
            except ValueError:
                args = {"raw": raw}
        calls.append({"id": "call_" + os.urandom(4).hex(), "type": "function",
                      "function": {"name": str(tc["name"]),
                                   "arguments": json.dumps(args if isinstance(args, dict)
                                                           else {})}})
    return LLMResponse(
        choices=[LLMChoice(
            message=LLMMessage(role="assistant", content=str(reply.get("text") or "") or None,
                               tool_calls=calls or None),
            finish_reason="tool_calls" if calls else "end_turn")],
        usage=usage)


def _kill(proc) -> None:
    # the whole tree: on Windows the CLI is a .cmd shim with node under it
    if not hostos.signal_tree(proc.pid, force=True):
        try:
            proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            pass


def _tail(text: str, n: int = 600) -> str:
    return " ".join(text.split())[-n:]


class _CLIModel(LLMProvider):
    binary = ""
    arguments_as = "object"      # how a tool call's arguments travel in the reply

    def __init__(self, model_id: str = "", timeout: float = 900.0, **_ignored):
        self.model_id = "" if model_id in ("", "default") else model_id
        self.timeout = timeout
        self.exe = shutil.which(self.binary) or self.binary

    # ── what a subclass supplies ─────────────────────────────────
    def _structured(self) -> bool:
        raise NotImplementedError

    def _structured_command(self, model: str, workdir: str, files: str, system: str,
                            want_tools: bool) -> tuple[list[str], dict]:
        """``(argv, extra environment)`` for the structured transport."""
        raise NotImplementedError

    def _structured_reply(self, rc: int, out: str, err: str, files: str,
                          want_tools: bool) -> LLMResponse:
        raise NotImplementedError

    def _rejected_options(self, rc: int, out: str, err: str) -> bool:
        """True when the CLI refused to start over an option it does not know and
        the call should be made once more without it."""
        return False

    def _command(self, model: str, workdir: str, out_file: str) -> list[str]:
        """argv for the text protocol (a CLI without the structured flags)."""
        raise NotImplementedError

    def _result(self, stdout: str, out_file: str) -> str:
        return stdout

    async def close(self) -> None:
        return None

    async def _run(self, cmd: list[str], stdin: str, workdir: str,
                   env: dict | None = None) -> tuple[int, str, str]:
        data = stdin.encode('utf-8')
        proc = await asyncio.create_subprocess_exec(
            *hostos.resolve_argv(cmd), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, cwd=workdir,
            env=env, **hostos.spawn_kwargs())
        # Let communicate finish draining both output pipes after an abort.
        # Cancelling it mid-write can strand stdin on a closing event loop.
        io = asyncio.create_task(proc.communicate(data))
        try:
            out, err = await asyncio.wait_for(asyncio.shield(io), self.timeout)
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            _kill(proc)
            try:
                await asyncio.wait_for(asyncio.gather(io, return_exceptions=True), 5)
            except asyncio.TimeoutError:
                pass
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise TimeoutError(f"{self.binary} wall timeout after {self.timeout}s") from None
        return (proc.returncode or 0, out.decode("utf-8", "replace"),
                err.decode("utf-8", "replace"))

    async def chat(self, model: str, messages: list[dict], temperature: float = 0.1,
                   max_tokens: int = 4096, tools: list[dict] | None = None,
                   tool_choice: str | None = None) -> LLMResponse:
        wanted = ("" if model in ("", "default") else model) or self.model_id
        with tempfile.TemporaryDirectory(prefix="kaos-model-") as root:
            # The CLI starts in an empty directory; the files it is pointed at
            # (prompt, schema, policy) live beside it, not inside.
            workdir, files = os.path.join(root, "cwd"), os.path.join(root, "files")
            os.mkdir(workdir)
            os.mkdir(files)
            from kaos.harness.attachments import split_images
            messages, images = split_images(messages)
            flags = []
            if images:
                import base64
                if self.binary != "codex" or not self._structured() or "--image" not in self._help():
                    raise ValueError("This CLI cannot accept images. Choose a vision model.")
                for n, image in enumerate(images):
                    source = image["source"]
                    suffix = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
                    path = os.path.join(files, f"image-{n}." + suffix[source["media_type"]])
                    with open(path, "xb") as f:
                        f.write(base64.b64decode(source["data"], validate=True))
                    flags.extend(["--image", path])
            if self._structured():
                system = system_text(messages, tools, self.arguments_as)
                turns = ClaudeCodeProvider._turns_text(messages)
                for _ in range(2):
                    cmd, extra = self._structured_command(wanted, workdir, files, system,
                                                          bool(tools))
                    if flags:
                        cmd[2:2] = flags
                    rc, out, err = await self._run(
                        cmd, turns, workdir, {**os.environ, **extra} if extra else None)
                    if not self._rejected_options(rc, out, err):
                        break
                return self._structured_reply(rc, out, err, files, bool(tools))
            out_file = os.path.join(files, "last-message")
            rc, out, err = await self._run(self._command(wanted, workdir, out_file),
                                           serialize_conversation(messages, tools) + _RULE,
                                           workdir)
            text = self._result(out, out_file).strip()
            if rc != 0 and not text:
                raise RuntimeError(f"{self.binary} exited {rc}: {err.strip()[-600:]}")
            if not text:
                raise RuntimeError(f"{self.binary} returned an empty reply")
        return parse_tool_response(text)


class CodexCLIProvider(_CLIModel):
    """``codex exec`` with the user's Codex login."""
    binary = "codex"
    arguments_as = "string"

    # Every feature that gives Codex a tool, a program to run or extra prompt
    # text. Only the ones this CLI lists are passed: it rejects unknown names.
    _OFF = ("shell_tool", "unified_exec", "code_mode_host", "apps", "plugins",
            "recommended_plugins", "skill_search", "tool_suggest", "view_image",
            "image_generation", "multi_agent", "multi_agent_v2", "goals", "sleep_tool",
            "memories", "browser_use", "browser_use_external", "computer_use", "hooks",
            "in_app_browser", "workspace_dependencies", "worktrees")
    _OFF_UNLISTED = ("apps", "browser_use", "computer_use", "hooks")
    # Prompt blocks and tools that are configuration keys, not features.
    _CONFIG = ('approval_policy="never"', "mcp_servers={}", 'web_search="disabled"',
               "project_doc_max_bytes=0", "include_environment_context=false",
               "include_permissions_instructions=false", "include_apps_instructions=false",
               "include_collaboration_mode_instructions=false",
               "skills.include_instructions=false")
    _OWN_MESSAGES = ("agent_message", "reasoning", "error", "todo_list")

    def _help(self) -> str:
        return _cli_text(self.exe, "exec", "--help")

    def _structured(self) -> bool:
        out = self._help()
        return "--output-schema" in out and "--json" in out

    def _features_off(self) -> list[str]:
        listed = {line.split()[0]: line.split()[-1]
                  for line in _cli_text(self.exe, "features", "list").splitlines()
                  if len(line.split()) >= 3}
        if not listed:
            if self._structured():
                logger.warning("codex did not list its features; its own tools could not "
                               "all be switched off")
            names = self._OFF_UNLISTED if "--disable" in self._help() or not self._help() else ()
        else:
            names = tuple(n for n in self._OFF if n in listed)
        return [arg for name in names for arg in ("--disable", name)]

    # What a model's catalog entry may force on whatever the features say: the
    # `exec` tool ("code mode"), sub-agents, apply_patch, search.
    _CATALOG_OFF = {"tool_mode": None, "multi_agent_version": None,
                    "experimental_supported_tools": [], "apply_patch_tool_type": None,
                    "supports_search_tool": False}
    _no_catalog = False

    def _catalog(self) -> str:
        """The CLI's own model catalog (names and settings, not a credential) with
        every model's tool switches off, as JSON; empty when it cannot be read."""
        key = (self.exe, "catalog")
        if key not in _HELP:
            text = ""
            try:
                data = json.loads(_cli_text(self.exe, "debug", "models") or "{}")
                models = [dict(m, **self._CATALOG_OFF) for m in data.get("models") or []
                          if isinstance(m, dict) and m.get("slug")]
                if models:
                    text = json.dumps({"models": models})
            except (ValueError, AttributeError):
                pass
            _HELP[key] = text
        return _HELP[key]

    def _rejected_options(self, rc: int, out: str, err: str) -> bool:
        if rc == 0 or self._no_catalog or any(
                line.startswith("{") for line in out.splitlines()) or not re.search(
                r"model_catalog_json|request_user_input|config\.toml|loading config", err, re.I):
            return False        # any other failure (sign-in, network) is not about options
        logger.warning("codex refused the options that remove its last tools (%s); "
                       "continuing without them", _tail(err, 200))
        self._no_catalog = True
        return True

    @staticmethod
    def _user_settings() -> dict:
        """The model and reasoning effort from the person's Codex config (settings,
        not credentials): the rest of that file is deliberately not loaded."""
        try:
            import tomllib
            home = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")
            with open(os.path.join(home, "config.toml"), "rb") as f:
                data = tomllib.load(f)
        except Exception:  # noqa: BLE001
            return {}
        return {k: str(data[k]) for k in ("model", "model_reasoning_effort")
                if isinstance(data.get(k), str)
                and re.fullmatch(r"[A-Za-z0-9._\-]{1,80}", data[k])}

    def _base(self, workdir: str) -> list[str]:
        out = self._help()

        def has(flag: str) -> bool:
            return not out or flag in out

        cmd = [self.exe, "exec"]
        if has("--sandbox"):
            cmd += ["--sandbox", "read-only"]
        cmd += [f for f in ("--skip-git-repo-check", "--ephemeral", "--ignore-rules") if has(f)]
        if has("--color"):
            cmd += ["--color", "never"]
        return cmd + ["-C", workdir]

    def _structured_command(self, model: str, workdir: str, files: str, system: str,
                            want_tools: bool) -> tuple[list[str], dict]:
        system_file = os.path.join(files, "system.md")
        with open(system_file, "w", encoding="utf-8") as f:
            f.write(system)
        cmd = self._base(workdir) + ["--json"]
        keep_config = os.environ.get("KAOS_CODEX_USER_CONFIG", "") not in ("", "0")
        settings: dict = {}
        if "--ignore-user-config" in self._help() and not keep_config:
            cmd.append("--ignore-user-config")
            settings = self._user_settings()
        for pair in self._CONFIG:
            cmd += ["-c", pair]
        cmd += ["-c", "model_instructions_file=" + json.dumps(system_file)]
        cmd += self._features_off()
        catalog = "" if self._no_catalog else self._catalog()
        if catalog:
            catalog_file = os.path.join(files, "models.json")
            with open(catalog_file, "w", encoding="utf-8") as f:
                f.write(catalog)
            cmd += ["-c", "model_catalog_json=" + json.dumps(catalog_file),
                    "-c", "tools.experimental_request_user_input.enabled=false"]
        model = model or settings.get("model", "")
        if model:
            cmd += ["--model", model]
        if settings.get("model_reasoning_effort"):
            cmd += ["-c", "model_reasoning_effort=" + json.dumps(
                settings["model_reasoning_effort"])]
        if want_tools:
            schema_file = os.path.join(files, "reply.schema.json")
            with open(schema_file, "w", encoding="utf-8") as f:
                json.dump(REPLY_SCHEMA, f)
            cmd += ["--output-schema", schema_file]
        return cmd + ["--output-last-message", os.path.join(files, "last-message"), "-"], {}

    def _structured_reply(self, rc: int, out: str, err: str, files: str,
                          want_tools: bool) -> LLMResponse:
        said, failure, own = "", "", []
        inp = outp = 0
        seen_usage = False
        for line in out.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if not isinstance(ev, dict):
                continue
            kind = ev.get("type")
            item = ev.get("item") if isinstance(ev.get("item"), dict) else {}
            if kind == "item.completed" and item.get("type") == "agent_message":
                said = str(item.get("text") or "")
            elif kind in ("item.started", "item.completed") and item.get("type") \
                    and item.get("type") not in self._OWN_MESSAGES:
                if item["type"] not in own:
                    own.append(item["type"])
            elif kind == "turn.completed" and isinstance(ev.get("usage"), dict):
                u = ev["usage"]
                seen_usage = True
                inp += int(u.get("input_tokens") or 0)      # cached tokens are included
                outp += int(u.get("output_tokens") or 0)
            elif kind == "turn.failed":
                e = ev.get("error")
                failure = str(e.get("message") if isinstance(e, dict) else e or "") or failure
            elif kind == "error":
                failure = str(ev.get("message") or "") or failure
        # A call to a tool that was switched off shows only as an error line.
        refused = len(re.findall(r"ERROR codex_core::tools\S*: error=", err))
        self.own_tool_attempts = len(own) + refused
        if own:
            logger.warning("codex used a tool of its own (%s) while running as a model; "
                           "it ran in the read-only sandbox, outside KAOS's journal",
                           ", ".join(own))
        elif refused:
            logger.info("codex tried %d tool call(s) of its own; they were refused", refused)
        try:
            with open(os.path.join(files, "last-message"), encoding="utf-8") as f:
                said = f.read() or said
        except OSError:
            pass
        said = said.strip()
        if failure or (rc != 0 and not said):
            raise RuntimeError(f"codex exec failed (rc={rc}): "
                               + (_tail(failure) or _tail(err) or "no output"))
        if not said:
            raise RuntimeError("codex returned an empty reply")
        usage = LLMUsage(inp, outp, inp + outp) if seen_usage else None
        return reply_from(said, usage, want_tools)

    def _command(self, model: str, workdir: str, out_file: str) -> list[str]:
        cmd = self._base(workdir) + ["-c", "mcp_servers={}"] + self._features_off() + [
            "--output-last-message", out_file]
        if model:
            cmd += ["--model", model]
        return cmd + ["-"]

    def _result(self, stdout: str, out_file: str) -> str:
        try:
            with open(out_file, encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""


class GeminiCLIProvider(_CLIModel):
    """``gemini -p`` with the user's Gemini login."""
    binary = "gemini"
    arguments_as = "object"

    _DENY_ALL = '[[rule]]\ntoolName = "*"\ndecision = "deny"\npriority = 999\n'
    _PROMPT = "Reply as the assistant to the conversation given on stdin."

    def _help(self) -> str:
        return _cli_text(self.exe, "--help")

    def _structured(self) -> bool:
        """JSON output for the reply, its token counts and its errors, and a
        policy file to take every tool away."""
        out = self._help()
        return "--output-format" in out and "--policy" in out

    def _mode(self) -> list[str]:
        out = self._help()
        cmd = []
        if not out or '"plan"' in out:
            cmd += ["--approval-mode", "plan"]
        if not out or "--skip-trust" in out:
            cmd.append("--skip-trust")
        return cmd

    def _structured_command(self, model: str, workdir: str, files: str, system: str,
                            want_tools: bool) -> tuple[list[str], dict]:
        out = self._help()
        system_file, policy = os.path.join(files, "system.md"), os.path.join(files, "deny.toml")
        with open(system_file, "w", encoding="utf-8") as f:
            f.write(system)
        with open(policy, "w", encoding="utf-8") as f:
            f.write(self._DENY_ALL)
        cmd = [self.exe] + self._mode() + ["--output-format", "json", "--policy", policy]
        if "--admin-policy" in out:
            cmd += ["--admin-policy", policy]
        if "--allowed-mcp-server-names" in out:
            cmd += ["--allowed-mcp-server-names", "kaos-none"]      # a name no server has
        if "--extensions" in out:
            cmd += ["--extensions", "none"]
        if model and model != "auto":
            cmd += ["--model", model]
        return cmd + ["--prompt", self._PROMPT], {"GEMINI_SYSTEM_MD": system_file}

    @staticmethod
    def _envelope(text: str) -> dict | None:
        """The CLI's JSON object in ``text``, which may have log lines around it."""
        for m in re.finditer(r"^\{", text, re.M):
            try:
                obj, _ = json.JSONDecoder().raw_decode(text[m.start():])
            except ValueError:
                continue
            if isinstance(obj, dict) and ("response" in obj or "error" in obj):
                return obj
        return None

    def _structured_reply(self, rc: int, out: str, err: str, files: str,
                          want_tools: bool) -> LLMResponse:
        env = self._envelope(out)
        if env is None or (rc != 0 and "error" not in env):
            env = self._envelope(err) or env        # a failure is reported on stderr
        if env is None:
            if rc != 0 or not out.strip():
                raise RuntimeError(f"gemini failed (rc={rc}): "
                                   + (_tail(err) or _tail(out) or "no output"))
            return reply_from(out.strip(), None, want_tools)    # not JSON after all
        error = env.get("error")
        if error:
            e = error if isinstance(error, dict) else {"message": str(error)}
            code = e.get("code")
            what = "authentication: " if code == 41 else ""
            raise RuntimeError(f"gemini failed (rc={rc}): {what}"
                               + " ".join(f"{e.get('type') or ''} {e.get('message') or ''}"
                                          .split())[:600])
        usage = None
        models = (env.get("stats") or {}).get("models") if isinstance(env.get("stats"), dict) \
            else None
        if isinstance(models, dict) and models:
            inp = outp = 0
            for m in models.values():
                t = m.get("tokens") if isinstance(m, dict) else None
                if isinstance(t, dict):
                    inp += int(t.get("prompt") or t.get("input") or 0)
                    outp += int(t.get("candidates") or 0) + int(t.get("thoughts") or 0)
            usage = LLMUsage(inp, outp, inp + outp)
        used = ((env.get("stats") or {}).get("tools") or {}).get("totalCalls") \
            if isinstance(env.get("stats"), dict) else 0
        if used:
            logger.warning("gemini used %s tool call(s) of its own while running as a model",
                           used)
        said = str(env.get("response") or "").strip()
        if not said:
            raise RuntimeError("gemini returned an empty reply")
        return reply_from(said, usage, want_tools)

    def _command(self, model: str, workdir: str, out_file: str) -> list[str]:
        cmd = [self.exe] + self._mode()
        if not self._help() or "--output-format" in self._help():
            cmd += ["--output-format", "text"]
        if model and model != "auto":
            cmd += ["--model", model]
        return cmd + ["--prompt", self._PROMPT]
