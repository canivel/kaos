[Tutorials](README.md) / Integrations

# Connect an editor and review hooks

An editor hook can carry context between your coding session and Kaos. Inspect what the hook runs before you rely on it in a real project.

[![Connect an editor and review hooks](../../website/assets/tutorials/editor.webp)](https://www.kaosharness.com/learn/editor)

**[Watch the narrated tutorial (0:35)](https://youtu.be/bRwTiRc-vfs?t=39)** · [Read online](https://www.kaosharness.com/guides/editor) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/harness.md)

## Before you start

Use an ACP-capable editor and a signed-in agent. The recording walks through configuration and the matching Kaos controls. Editor settings vary by client.

## 1. Register the command

Configure your editor to launch Kaos over standard input and output. Choose the agent you already use.

This example uses the Zed settings format. Use the absolute path to kaos if the editor cannot find it.

```
{"agent_servers":{"Kaos":{"command":"kaos","args":["acp","-a","claude"]}}}
```

## 2. Check the session

Open a project in the editor, start a Kaos session and request a plan. Review the advertised commands and permission prompts.

```
/plan Explain the tests for this project without changing files
```

## 3. Inspect extensions

List loaded plugins and their errors in the same environment. Confirm the expected providers and tools are available.

```
kaos plugins
```

## 4. Test a local hook

For the built-in agent, add a trusted post tool hook to your user configuration. Make a practice edit and read the lint output.

Merge the entry into your own  /.kaos/hooks.json after reviewing the command and installing Ruff. A pre_tool hook can block an action with exit code 2. Vendor agents use their own tool hooks.

```
{"post_tool":[{"match":"edit_file|write_file","command":"ruff check --quiet ."}]}
```

## Check your result

The editor returns a plan without editing files. In a separate built-in agent chat, lint feedback follows the matching edit. Remove the sample hook after practice.

Check that a single edit produces the expected event. Duplicate hooks can record the same action twice.
