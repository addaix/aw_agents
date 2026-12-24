"""
OpenAPI/FastAPI adapter for AW agents.

This adapter wraps any AgentBase subclass to expose it as a REST API
with OpenAPI spec for use with ChatGPT Custom GPTs.
"""

from __future__ import annotations

import os
import re
import secrets
import sys
from collections.abc import Sequence
from typing import Any, Dict, Optional
from pathlib import Path

try:
    from fastapi import Depends, FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.security import HTTPBearer
    from pydantic import BaseModel, Field, create_model
    import uvicorn

    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False
    print(  # standard output may be an MCP server's, and carry its protocol
        "Warning: fastapi not installed. Install with: pip install fastapi uvicorn pydantic",
        file=sys.stderr,
    )

from aw_agents.adapters.json_types import annotation_from_json_type
from aw_agents.base import AgentBase


API_KEY_ENV_VAR = "AW_AGENTS_API_KEY"


class OpenAPIAdapter:
    """
    Adapter to expose an AgentBase as a FastAPI/OpenAPI service.

    Every tool call must carry the key: `Authorization: Bearer <api_key>`.

    Usage:
        agent = YourAgent()
        adapter = OpenAPIAdapter(agent, title="Your Agent API")
        adapter.run(port=8000)
    """

    def __init__(
        self,
        agent: AgentBase,
        *,
        title: str = "AI Agent API",
        description: str = "AI Agent exposed via OpenAPI",
        version: str = "1.0.0",
        server_url: Optional[str] = None,
        api_key: Optional[str] = None,
        cors_origins: Sequence[str] = (),
    ):
        """
        Initialize OpenAPI adapter.

        Args:
            agent: Agent instance to wrap
            title: API title
            description: API description
            version: API version
            server_url: Optional server URL for OpenAPI schema (e.g., for ngrok)
            api_key: The key callers must send (default: the AW_AGENTS_API_KEY
                environment variable, else a new one, which `run` prints)
            cors_origins: Web pages (origins) allowed to call the API from a browser
        """
        if not FASTAPI_AVAILABLE:
            raise ImportError(
                "fastapi required. Install with: pip install fastapi uvicorn pydantic"
            )

        self.agent = agent.for_remote_callers()
        key = (api_key or "").strip() or os.environ.get(API_KEY_ENV_VAR, "").strip()
        self._new_key = not key
        self._api_key = key or secrets.token_urlsafe(32)
        if not re.fullmatch("[!-~]+", self._api_key):  # what a header can carry
            raise ValueError("The API key must be ASCII characters, without spaces")

        # Get metadata from agent
        metadata = agent.get_metadata()

        self.app = FastAPI(
            title=title or metadata.get("name", "AI Agent API"),
            description=description
            or metadata.get("description", "AI Agent exposed via OpenAPI"),
            version=version or metadata.get("version", "1.0.0"),
        )

        if isinstance(cors_origins, str):
            cors_origins = [cors_origins]
        if cors_origins:
            self.app.add_middleware(
                CORSMiddleware,
                allow_origins=list(cors_origins),
                allow_methods=["*"],
                allow_headers=["*"],
            )

        self.server_url = server_url
        self._setup_routes()

    @property
    def api_key(self) -> str:
        """The key callers must send."""
        return self._api_key

    def _setup_routes(self):
        """Set up FastAPI routes from agent tools."""

        # Root endpoint
        @self.app.get("/")
        async def root():
            """Root endpoint with API information."""
            metadata = self.agent.get_metadata()
            return {
                "name": metadata.get("name"),
                "version": metadata.get("version"),
                "description": metadata.get("description"),
                "docs": "/docs",
                "openapi": "/openapi.json",
            }

        # Health check
        @self.app.get("/health")
        async def health_check():
            """Health check endpoint."""
            return {"status": "healthy"}

        # Not annotated: FastAPI would look the local names up in the module
        def require_key(credentials=Depends(HTTPBearer(auto_error=False))):
            given = credentials.credentials if credentials else ""
            if not secrets.compare_digest(given.encode(), self.api_key.encode()):
                raise HTTPException(
                    status_code=401,
                    detail="Send the server's key: 'Authorization: Bearer <key>'",
                    headers={"WWW-Authenticate": "Bearer"},
                )

        self._tool_dependencies = [Depends(require_key)]

        # Create endpoints for each tool
        for tool in self.agent.get_tools():
            self._create_tool_endpoint(tool)

    def _create_tool_endpoint(self, tool: Dict[str, Any]):
        """Create a FastAPI endpoint for a tool."""
        name = tool["name"]
        description = tool["description"]
        parameters = tool["parameters"]

        # Create Pydantic model for request
        request_model = self._create_pydantic_model(f"{name}_request", parameters)

        # Create Pydantic model for response
        response_model = create_model(
            f"{name}_response",
            success=(bool, Field(..., description="Whether operation succeeded")),
            data=(Optional[Any], Field(None, description="Result data")),
            message=(Optional[str], Field(None, description="Message")),
            warnings=(Optional[list[str]], Field(None, description="Warnings")),
            metadata=(Optional[Dict[str, Any]], Field(None, description="Metadata")),
        )

        # Create endpoint
        @self.app.post(
            f"/{name.replace('_', '-')}",
            response_model=response_model,
            description=description,
            dependencies=self._tool_dependencies,
        )
        async def tool_endpoint(request: request_model):  # type: ignore
            try:
                result = self.agent.execute_tool(name, request.dict())
                return result
            except Exception as e:
                raise HTTPException(status_code=500, detail=str(e))

        # Store endpoint reference (needed for FastAPI)
        setattr(self, f"_endpoint_{name}", tool_endpoint)

    def _create_pydantic_model(
        self, model_name: str, json_schema: Dict[str, Any]
    ) -> type[BaseModel]:
        """Create a Pydantic model from JSON schema."""
        properties = json_schema.get("properties", {})
        required = set(json_schema.get("required", []))

        fields = {}
        for prop_name, prop_schema in properties.items():
            prop_type = self._json_type_to_python(prop_schema.get("type", "string"))
            prop_desc = prop_schema.get("description", "")

            if prop_name in required:
                fields[prop_name] = (prop_type, Field(..., description=prop_desc))
            else:
                fields[prop_name] = (
                    Optional[prop_type],
                    Field(None, description=prop_desc),
                )

        return create_model(model_name, **fields)  # type: ignore

    def _json_type_to_python(self, json_type: Any) -> Any:
        """Convert a JSON-schema type (one name, or a union list of names) to a Python type.

        An unknown type is ``str``; a union is the ``Union`` of its known types (see
        :func:`aw_agents.adapters.json_types.annotation_from_json_type`).
        """
        return annotation_from_json_type(json_type, unknown=str)

    def _customize_openapi_schema(self, host: str, port: int):
        """Add servers field to OpenAPI schema."""
        if self.app.openapi_schema:
            return self.app.openapi_schema

        # Use get_openapi to generate the schema (instead of calling self.app.openapi())
        from fastapi.openapi.utils import get_openapi

        openapi_schema = get_openapi(
            title=self.app.title,
            version=self.app.version,
            description=self.app.description,
            routes=self.app.routes,
        )

        # Use localhost instead of 0.0.0.0 for the schema URL
        # 0.0.0.0 is a bind address, not a valid URL
        if self.server_url:
            server_url = self.server_url
        else:
            schema_host = "localhost" if host in ("0.0.0.0", "::") else host
            if ":" in schema_host:  # IPv6
                schema_host = f"[{schema_host}]"
            server_url = f"http://{schema_host}:{port}"

        openapi_schema["servers"] = [
            {"url": server_url, "description": "Development server"}
        ]

        self.app.openapi_schema = openapi_schema
        return openapi_schema

    def run(self, host: str = "127.0.0.1", port: int = 8000, **kwargs):
        """
        Run the FastAPI server.

        Args:
            host: Host to bind to. The default takes calls from this machine only,
                a tunnel such as ngrok included; "0.0.0.0" takes them from the network
            port: Port to bind to
            **kwargs: Additional uvicorn arguments
        """
        self.app.openapi = lambda: self._customize_openapi_schema(host, port)
        if self._new_key:
            print(f"API key for this run: {self.api_key}")
            print(
                f"  To keep one key, set {API_KEY_ENV_VAR} before you start.",
                flush=True,
            )
        uvicorn.run(self.app, host=host, port=port, **kwargs)


def create_api_server_script(
    agent_class, output_path: Path, *, default_port: int = 8000
):
    """
    Generate an API server script for an agent.

    Args:
        agent_class: Agent class to wrap
        output_path: Path to write the script
        default_port: Default port for the server
    """
    # Determine module path for import
    agent_module = agent_class.__module__
    if agent_module.startswith("aw_agents."):
        # Extract the submodule (e.g., 'agents.download' from 'aw_agents.agents.download.agent')
        parts = agent_module.split(".")
        if len(parts) > 3:
            import_module = ".".join(parts[:3])  # aw_agents.agents.download
        elif len(parts) > 2:
            import_module = ".".join(parts[:2])  # aw_agents.agents
        else:
            import_module = agent_module
    else:
        import_module = agent_module

    script_content = f'''r"""
FastAPI Server for {agent_class.__name__}

Auto-generated API server script.

To run:
    python {output_path.name} [--port PORT]

To use with ChatGPT Custom GPT:
1. Start this server
2. Go to https://chat.openai.com/gpts/editor
3. Create a Custom GPT
4. Add action using schema from: http://localhost:{default_port}/openapi.json
5. Set its authentication to "API key", type "Bearer", with the key this server
   prints at start, or the one you put in {API_KEY_ENV_VAR}
"""

import argparse
from aw_agents.adapters.openapi import OpenAPIAdapter
from {import_module} import {agent_class.__name__}


def main():
    parser = argparse.ArgumentParser(description='Run {agent_class.__name__} API server')
    parser.add_argument('--port', type=int, default={default_port}, help='Port to run on')
    parser.add_argument('--host', type=str, default='127.0.0.1', help='Host to bind to')
    args = parser.parse_args()
    
    agent = {agent_class.__name__}()
    adapter = OpenAPIAdapter(agent)
    
    print(f"Starting {agent_class.__name__} API server...")
    print(f"  OpenAPI spec: http://localhost:{{args.port}}/openapi.json")
    print(f"  Docs: http://localhost:{{args.port}}/docs")
    
    adapter.run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
'''

    output_path.write_text(script_content, encoding="utf-8")
    output_path.chmod(0o755)

    return output_path
