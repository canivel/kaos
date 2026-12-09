"""A tiny MCP server for tests: two tools over stdio."""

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


if __name__ == "__main__":
    app.run()
