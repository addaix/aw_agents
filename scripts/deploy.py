#!/usr/bin/env python
"""
Write a script that serves an agent, to Claude (MCP) or to ChatGPT (HTTP).

Usage:
    python scripts/deploy.py mcp DownloadAgent --output mcp_download.py
    python scripts/deploy.py api DownloadAgent --output api_download.py --port 8000
"""

import argparse
import importlib
import json
import sys
from pathlib import Path

from aw_agents.adapters import create_api_server_script, create_mcp_server_script


def find_agent_class(agent_name: str) -> type:
    """The agent class of that name: `DownloadAgent` is in `aw_agents.agents.download`."""
    module_name = agent_name.lower().replace("agent", "")
    module = importlib.import_module(f"aw_agents.agents.{module_name}")
    return getattr(module, agent_name)


def deploy_mcp(agent_class: type, args: argparse.Namespace):
    """Write an MCP server script and say how to add it to Claude Desktop."""
    name = args.server_name or agent_class.__name__.lower().replace("agent", "")
    path = create_mcp_server_script(agent_class, name, args.output)
    entry = {"command": sys.executable, "args": [str(path.absolute())]}
    print(f"Created MCP server script: {path}")
    print("\nTo use with Claude Desktop, add to your config:")
    print(json.dumps({"mcpServers": {name: entry}}, indent=2))


def deploy_api(agent_class: type, args: argparse.Namespace):
    """Write an API server script and say how to run it for ChatGPT."""
    path = create_api_server_script(agent_class, args.output, default_port=args.port)
    print(f"Created API server script: {path}")
    print(f"\nTo run:\n  python {path}")
    print("\nTo use with ChatGPT Custom GPT:")
    print("  1. Start the server")
    print(f"  2. Import schema from: http://localhost:{args.port}/openapi.json")


def main():
    """Parse the command line and write the script."""
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    kinds = parser.add_subparsers(dest="kind", required=True)
    mcp = kinds.add_parser("mcp", help="A server script for Claude (MCP)")
    mcp.add_argument("--server-name", help="MCP server name (default: from the agent)")
    mcp.set_defaults(deploy=deploy_mcp)
    api = kinds.add_parser("api", help="A server script for ChatGPT (HTTP)")
    api.add_argument("--port", type=int, default=8000, help="Default port")
    api.set_defaults(deploy=deploy_api)
    for kind in (mcp, api):
        kind.add_argument("agent_name", help="Agent class name (e.g., DownloadAgent)")
        kind.add_argument("--output", "-o", type=Path, required=True)
    args = parser.parse_args()

    try:
        agent_class = find_agent_class(args.agent_name)
    except (ImportError, AttributeError) as e:
        print(f"Error: Could not import {args.agent_name}\n  {e}")
        return 1
    args.deploy(agent_class, args)


if __name__ == "__main__":
    sys.exit(main())
