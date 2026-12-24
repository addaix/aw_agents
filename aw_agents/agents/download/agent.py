"""
Download Agent - Smart content downloader with context-aware naming.

This agent wraps the core download functionality and exposes it through
the AgentBase interface for use with multiple chatbot platforms.
"""

import copy
import functools
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from aw_agents.base import AgentBase, ToolExecutionResult, create_json_schema

# Import the core download logic
try:
    from .download_core import DownloadEngine
except ImportError:
    # Support running as a script
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from aw_agents.agents.download.download_core import DownloadEngine


class DownloadAgent(AgentBase):
    """
    Smart download agent with context-aware naming and intelligent link handling.

    Features:
    - Detects landing pages and finds actual download links
    - Special handling for GitHub, HuggingFace, Kaggle
    - Context-aware file naming
    - Multiple content type support

    >>> agent = DownloadAgent()
    >>> tools = agent.get_tools()
    >>> len(tools) >= 3
    True
    """

    def __init__(
        self, default_download_dir: Optional[Union[str, Path]] = None, **kwargs
    ):
        """
        Initialize the download agent.

        Args:
            default_download_dir: Default directory for downloads
            **kwargs: Additional arguments for DownloadEngine
        """
        self.engine = DownloadEngine(
            default_download_dir=default_download_dir, **kwargs
        )

    def for_remote_callers(self) -> "DownloadAgent":
        """A copy of this agent, as it is now, kept to its default download directory."""
        agent = copy.copy(self)
        agent.engine = copy.copy(self.engine)
        agent.engine.confined = True
        return agent

    def get_tools(self) -> List[Dict[str, Any]]:
        """Return tool definitions for this agent."""
        default_dir = (
            "A folder inside the download folder. Default: the download folder"
            if self.engine.confined
            else "Default: ~/Downloads"
        )
        return [
            {
                "name": "download_content",
                "description": (
                    "Download content from a URL with intelligent handling. "
                    "Automatically detects landing pages and finds actual download links. "
                    "Handles PDFs, datasets, and other content types. "
                    "Generates context-aware filenames; when another file has the "
                    "name, the new one gets a number. "
                    "Special support for GitHub, HuggingFace, Kaggle, and academic papers."
                ),
                "parameters": create_json_schema(
                    properties={
                        "url": {
                            "type": "string",
                            "description": "URL to download from",
                        },
                        "context": {
                            "type": "string",
                            "description": (
                                "Context about the content (title, description) - "
                                "used to generate a meaningful filename"
                            ),
                        },
                        "download_dir": {
                            "type": "string",
                            "description": (
                                f"Optional: Directory to download to. {default_dir}"
                            ),
                        },
                        "filename": {
                            "type": "string",
                            "description": "Optional: Override automatic filename generation "
                            "(a name inside the download folder)",
                        },
                    },
                    required=["url"],
                ),
            },
            {
                "name": "download_multiple",
                "description": (
                    "Download multiple URLs at once. "
                    "Returns paths to all downloaded files. "
                    "Each URL can have its own context for filename generation."
                ),
                "parameters": create_json_schema(
                    properties={
                        "urls": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of URLs to download",
                        },
                        "contexts": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "Optional: List of contexts (one per URL) "
                                "for filename generation"
                            ),
                        },
                        "download_dir": {
                            "type": "string",
                            "description": (
                                f"Optional: Directory to download to. {default_dir}"
                            ),
                        },
                    },
                    required=["urls"],
                ),
            },
            {
                "name": "list_downloads",
                "description": (
                    "List files in the downloads directory. "
                    "Helps track what has been downloaded."
                ),
                "parameters": create_json_schema(
                    properties={
                        "download_dir": {
                            "type": "string",
                            "description": (
                                f"Optional: Directory to list. {default_dir}"
                            ),
                        },
                        "pattern": {
                            "type": "string",
                            "description": (
                                "Optional: Glob pattern to filter files "
                                '(e.g., "*.pdf", "*.csv")'
                            ),
                        },
                    },
                    required=[],
                ),
            },
        ]

    def execute_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a tool with given arguments."""

        if name == "download_content":
            return self._download_content(**arguments)
        elif name == "download_multiple":
            return self._download_multiple(**arguments)
        elif name == "list_downloads":
            return self._list_downloads(**arguments)
        else:
            return ToolExecutionResult.error_result(
                message=f"Unknown tool: {name}"
            ).to_dict()

    def _download_content(
        self,
        url: str,
        context: Optional[str] = None,
        download_dir: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Download a single file."""
        try:
            result = self.engine.download(
                url, context=context, download_dir=download_dir, filename=filename
            )

            # Format message
            message = f"Downloaded successfully to: {result['path']}"

            return ToolExecutionResult.success_result(
                data={"path": result["path"], "url": result["url"]},
                message=message,
                warnings=result.get("warnings", []),
                metadata=result.get("metadata", {}),
            ).to_dict()

        except Exception as e:
            return ToolExecutionResult.error_result(
                message=f"Failed to download {url}: {str(e)}"
            ).to_dict()

    def _download_multiple(
        self,
        urls: List[str],
        contexts: Optional[List[str]] = None,
        download_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Download multiple files."""
        try:
            results = self.engine.download_multiple(
                urls, contexts=contexts, download_dir=download_dir
            )

            successful = sum(1 for r in results if r["path"])
            failed = len(results) - successful

            message = f"Downloaded {successful}/{len(results)} files"
            if failed > 0:
                message += f" ({failed} failed)"

            return ToolExecutionResult.success_result(
                data={
                    "results": results,
                    "total": len(results),
                    "successful": successful,
                    "failed": failed,
                },
                message=message,
            ).to_dict()

        except Exception as e:
            return ToolExecutionResult.error_result(
                message=f"Failed to download files: {str(e)}"
            ).to_dict()

    def _list_downloads(
        self, download_dir: Optional[str] = None, pattern: Optional[str] = None
    ) -> Dict[str, Any]:
        """List downloaded files."""
        try:
            pattern = pattern or "*"
            target_dir = self.engine.resolve_dir(download_dir)
            self.engine.check_name(pattern)

            if not target_dir.exists():
                return ToolExecutionResult.error_result(
                    message=f"Directory does not exist: {target_dir}"
                ).to_dict()

            files = sorted(target_dir.glob(pattern))
            file_list = [
                {
                    "name": f.name,
                    "path": str(f),
                    "size": f.stat().st_size,
                    "size_formatted": self._format_size(f.stat().st_size),
                }
                for f in files
                if f.is_file()
                and self.engine.allows(f)
                and not (f.name.startswith(".") and f.suffix == ".part")  # unfinished
            ]

            message = f"Found {len(file_list)} files in {target_dir}"

            return ToolExecutionResult.success_result(
                data={
                    "directory": str(target_dir),
                    "files": file_list,
                    "total": len(file_list),
                },
                message=message,
            ).to_dict()

        except Exception as e:
            return ToolExecutionResult.error_result(
                message=f"Failed to list files: {str(e)}"
            ).to_dict()

    @staticmethod
    def _format_size(bytes: int) -> str:
        """Format file size in human-readable format."""
        for unit in ["B", "KB", "MB", "GB"]:
            if bytes < 1024.0:
                return f"{bytes:.1f} {unit}"
            bytes /= 1024.0
        return f"{bytes:.1f} TB"

    def get_metadata(self) -> Dict[str, Any]:
        """Get agent metadata."""
        return {
            "name": "DownloadAgent",
            "version": "1.0.0",
            "description": (
                "Smart content downloader with context-aware naming and "
                "intelligent link handling"
            ),
        }


def _print_banner():
    """Print a banner for the download agent."""
    print("=" * 70)
    print("  Download Agent Server")
    print("  Smart content downloader with context-aware naming")
    print("=" * 70)
    print()


def _mcp_adapter(say):
    """The agent as an MCP server; None, once `say` has told why, where that is not possible."""
    try:
        from aw_agents.adapters import MCPAdapter

        return MCPAdapter(DownloadAgent(), "download-agent")
    except ImportError as e:
        say(f"❌ Error: MCP adapter not available ({e}).")
        say("   Install with: pip install 'aw_agents[mcp]'")


def _run_mcp_server():
    """
    Run the MCP server for Claude Desktop.

    Its standard output carries the protocol, so all it has to say goes to standard error.
    """
    say = functools.partial(print, file=sys.stderr)
    adapter = _mcp_adapter(say)
    if adapter is None:
        return 1

    say("Download Agent: MCP server, waiting for a client on standard input.")
    say("To add it to Claude Desktop, run this command once with --install.")

    try:
        adapter.run_sync()
    except KeyboardInterrupt:
        say("\n✓ Server stopped")
        return 0
    except Exception as e:
        say(f"\n❌ Error running server: {e}")
        return 1


# How this module is named on a command line: its file, or the module after `-m`.
_THIS_AGENT_RE = re.compile(
    r"(.*[/\\])?aw_agents[/\\]agents[/\\]download[/\\]agent\.py"
    r"|aw_agents\.agents\.download(\.agent)?"
)


def _starts_this_agent(entry) -> bool:
    """
    Whether an entry of Claude Desktop's settings runs this module.

    >>> _starts_this_agent({"args": ["-m", "aw_agents.agents.download.agent"]})
    True
    >>> _starts_this_agent({"args": ["server-filesystem", "/home/me/aw_agents_data"]})
    False
    """
    args = entry.get("args") if isinstance(entry, dict) else None
    return isinstance(args, list) and any(
        _THIS_AGENT_RE.fullmatch(os.path.normpath(str(arg))) for arg in args
    )


def _install_in_claude_desktop():
    """
    Add this server to Claude Desktop's settings, or update how it is started.

    Anything else an existing entry says, such as its `env`, stays. What an entry holds is
    never shown, since a password can be in it. A 'download' server that is not this one is
    left as it is.
    """
    if _mcp_adapter(print) is None:  # Claude Desktop could not start it either
        return 1
    entry = {"command": sys.executable, "args": [os.path.abspath(__file__)]}

    try:
        from aw.util import claude_desktop_config

        servers = claude_desktop_config()
        old = servers["download"] if "download" in servers else None
        if old is None or _starts_this_agent(old):
            servers["download"] = {**(old or {}), **entry}
            installed = True
        else:
            installed = False
    except Exception as e:
        print(f"Error: could not update Claude Desktop's settings: {e}")
        print("The entry they need, in claude_desktop_config.json:")
        print(json.dumps({"mcpServers": {"download": entry}}, indent=2))
        return 1

    print(f"Claude Desktop's settings: {servers.filepath}")
    if not installed:
        print("Error: they have a 'download' server that this command did not write.")
        print("Nothing was changed. To replace it, remove it and run this again.")
        return 1
    print("The 'download' server in them is now started with:")
    print(json.dumps(entry, indent=2))
    print("Now quit Claude Desktop completely and open it again.")
    print("To remove the server: del claude_desktop_config()['download'] (aw.util)")


def _run_api_server(
    port: int = 8000, server_url: Optional[str] = None, host: str = "127.0.0.1"
):
    """Run the OpenAPI/FastAPI server for ChatGPT."""
    try:
        from aw_agents.adapters import OpenAPIAdapter
    except ImportError:
        print("❌ Error: OpenAPI adapter not available.")
        print("   Install with: pip install fastapi uvicorn")
        return 1

    _print_banner()
    print(f"Starting FastAPI server for ChatGPT Custom GPT on port {port}...")
    print()

    agent = DownloadAgent()
    adapter = OpenAPIAdapter(agent, title="Download Agent API", server_url=server_url)

    # Print instructions
    print("✓ Server will start momentarily!")
    print()

    if not server_url:
        print("⚠️  IMPORTANT: ChatGPT cannot access localhost!")
        print("   You must use ngrok or deploy to a public server.")
        print()
        print("   Quick setup with ngrok:")
        print(f"   1. Run: ngrok http {port}")
        print("   2. Copy the ngrok URL (e.g., https://abc123.ngrok.io)")
        print("   3. Rerun with: --server-url https://abc123.ngrok.io")
        print()

    print("📋 To use with ChatGPT Custom GPT:")
    print()
    print("1. The server will be available at:")
    if server_url:
        print(f"   {server_url}")
        print(f"   OpenAPI schema: {server_url}/openapi.json")
        print(f"   API docs: {server_url}/docs")
    else:
        print(f"   http://localhost:{port} (local only - not accessible to ChatGPT)")
        print(f"   OpenAPI schema: http://localhost:{port}/openapi.json")
        print(f"   API docs: http://localhost:{port}/docs")
    print()
    print("2. In ChatGPT Custom GPT editor:")
    print("   - Click 'Create new action'")
    if server_url:
        print(f"   - Import schema from: {server_url}/openapi.json")
        print("   - Authentication: API key, type Bearer, with the server's key:")
        print("     yours if you set AW_AGENTS_API_KEY, else the one shown below")
        print("   - ChatGPT can now call your agent!")
    else:
        print("   - You need a public URL (see ngrok instructions above)")
    print()
    if not server_url:
        print("3. Alternative: Deploy to a cloud service")
        print("   - Railway, Render, Fly.io, etc.")
        print("   - Then use --host 0.0.0.0, and --server-url with your deployment URL")
    else:
        print("3. You're all set!")
        print(f"   - ChatGPT will use: {server_url}")
        print("   - Make sure this server stays running")
    print()
    print("🚀 Starting server now...")
    print("-" * 70)
    print("-" * 70)
    print()

    try:
        adapter.run(host=host, port=port)
    except KeyboardInterrupt:
        print("\n\n✓ Server stopped")
        return 0
    except Exception as e:
        print(f"\n❌ Error running server: {e}")
        return 1


def main():
    """Main entry point for running the agent as a server."""
    import argparse

    for stream in (sys.stdout, sys.stderr):  # not every console can write every sign
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    parser = argparse.ArgumentParser(
        description="Run the Download Agent server",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Add the server to Claude Desktop, which then starts it by itself
  python -m aw_agents.agents.download.agent --install

  # Run MCP server for Claude Desktop (default)
  python -m aw_agents.agents.download.agent
  python -m aw_agents.agents.download.agent --mcp
  
  # Run API server for ChatGPT
  python -m aw_agents.agents.download.agent --api
  python -m aw_agents.agents.download.agent --api --port 8080
  
  # Run API server with custom server URL (e.g., for ngrok)
  python -m aw_agents.agents.download.agent --api --server-url https://abc123.ngrok.io
        """,
    )

    parser.add_argument(
        "--install",
        action="store_true",
        help="Add the MCP server to Claude Desktop's settings, and stop there",
    )
    parser.add_argument(
        "--mcp", action="store_true", help="Run MCP server for Claude Desktop (default)"
    )
    parser.add_argument(
        "--api", action="store_true", help="Run OpenAPI/FastAPI server for ChatGPT"
    )
    parser.add_argument(
        "--port", type=int, default=8000, help="Port for API server (default: 8000)"
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Address the API server listens on (default: this machine only; "
        "0.0.0.0 takes calls from the network)",
    )
    parser.add_argument(
        "--server-url",
        type=str,
        help="Server URL for OpenAPI schema (e.g., ngrok URL like https://abc123.ngrok.io)",
    )

    args = parser.parse_args()

    if args.install + args.mcp + args.api > 1:
        print("❌ Error: Cannot do more than one of these at a time")
        print("   Choose one: --install, --mcp or --api")
        return 1

    # Default to MCP if none specified
    if args.install:
        return _install_in_claude_desktop()
    elif not args.api:
        return _run_mcp_server()
    else:
        return _run_api_server(
            port=args.port, server_url=args.server_url, host=args.host
        )


if __name__ == "__main__":
    sys.exit(main())
