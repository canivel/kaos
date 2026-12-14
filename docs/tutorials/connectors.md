[Tutorials](README.md) / Desktop

# Connect a custom MCP server

A custom MCP server can be reachable only on your company network. Check that connection first, then authorize access and test one read-only tool.

[![Connect a custom MCP server](../../website/assets/tutorials/connectors.webp)](https://www.kaosharness.com/learn/connectors)

**[Watch the narrated tutorial (0:31)](https://youtu.be/PYU2wTi6sEw?t=280)** · [Read online](https://www.kaosharness.com/guides/connectors) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md)

## Before you start

Get the server URL from its operator. This walkthrough uses a temporary local OAuth server with one tool. Its address is only an example.

## 1. Open Connectors

Connect to your VPN if the service is private. Choose Connectors, then Add custom MCP at the top.

## 2. Enter the server

Give it a recognizable name. Paste the service address and choose Add and connect.

For a local server use its trusted launch command. That program manages its own sign-in. Keep credentials out of URLs.

## 3. Approve in the browser

Check the account and requested access. If a tab does not appear, select Open sign-in page and complete the authorization.

You have five minutes for browser authorization. Cancel and retry if it expires. If no login appears, check the VPN and endpoint first.

## 4. Test in a new chat

Look for the tool count. Start a new conversation and list connectors to confirm which tools the agent can use.

Ask for a harmless read first. In this demo the identity tool confirms a signed-in connection.

```
/connectors
```

## Check your result

The connector reports its tools and the new session can use them. Check the selected agent if the tool appears only in Settings.

If the browser never opens, confirm the VPN and server address before retrying. A connection timeout can happen before sign-in starts.
