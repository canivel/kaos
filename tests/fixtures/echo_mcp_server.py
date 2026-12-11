"""A tiny MCP server for tests: two tools, a resource and a prompt over stdio."""

import os

from mcp.server.fastmcp import FastMCP

app = FastMCP("echo")


@app.tool()
def echo(text: str) -> str:
    """Return the text it was given."""
    return f"echo: {text}"


@app.tool()
def secret() -> str:
    """Return the value of ECHO_SECRET."""
    return os.environ.get("ECHO_SECRET", "(unset)")


@app.resource("notes://today")
def today() -> str:
    """Today's note."""
    return "ship the connectors"


@app.prompt()
def shout(text: str) -> str:
    """Ask for the text in capitals."""
    return f"Repeat this in capitals: {text}"


if __name__ == "__main__":
    app.run()
