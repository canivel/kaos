[Tutorials](README.md) / Integrations

# Expose Kaos tools to an MCP client

An editor can inspect Kaos sessions through MCP without opening the desktop app. Start with a read-only query to confirm which project and database it sees.

[![Expose Kaos tools to an MCP client](../../website/assets/tutorials/mcp.webp)](https://www.kaosharness.com/learn/mcp)

**[Watch the narrated tutorial (0:35)](https://youtu.be/bRwTiRc-vfs?t=0)** · [Read online](https://www.kaosharness.com/guides/mcp) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/mcp-integration.md)

## Before you start

Use a trusted MCP client and an isolated project directory. Python users need the mcp extra. The tool responses in this recording came from a local stdio client.

## 1. Choose one integration

For Claude Code, configure project scope in the intended folder. Inspect the generated files before accepting them.

For another client, skip this step and configure the server directly. Avoid adding the same server twice.

```
kaos connect claude-code --scope project
```

## 2. Configure the server

Set the command to kaos and the arguments to serve with standard input and output. Let the client launch the process.

Use an absolute database path if the client starts in another directory. The following JSON is a minimal server entry.

```
{"command":"kaos","args":["serve","--transport","stdio"]}
```

## 3. Inspect available tools

Reconnect and ask the client to list its tools. Find the tool that creates an empty agent before approving any action.

Use the client’s tool list. The displayed tools/list operation is part of the protocol. It is not a shell command.

```
tools/list
```

## 4. Try an empty agent

Call the empty agent tool with the name gate. Copy its identifier and request agent status to confirm the connection.

Give agent_status the returned agent_id. Use a disposable database when exploring write tools.

```
agent_spawn_only {"name": "gate"}
```

## Check your result

The new agent has initialized status and needs no model call. For missing tools check the executable path, database and installed extras.

Check the working directory and the database path if the client connects but the expected runs are missing.
