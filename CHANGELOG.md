# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.15] - 2026-12-24

- A download takes its extension from the file's name when the type says little ([#20](https://github.com/addaix/aw_agents/pull/20))

## [0.1.14] - 2026-12-24

- One deploy script instead of two; files nobody uses are gone ([#23](https://github.com/addaix/aw_agents/pull/23))

## [0.1.13] - 2026-12-24

- The MCP server leaves Claude Desktop's settings alone; --install writes them ([#21](https://github.com/addaix/aw_agents/pull/21))

## [0.1.12] - 2026-12-23

- Small points of the download tool: cut answers, links, folders, warnings ([#19](https://github.com/addaix/aw_agents/pull/19))

## [0.1.11] - 2026-12-23

- Downloads get a name of their own; the HTTP server asks for a key ([#18](https://github.com/addaix/aw_agents/pull/18))

## [0.1.10] - 2026-12-23

### Fixed

- fix(download): write only inside the download folder, under a clean name ([#16](https://github.com/addaix/aw_agents/pull/16))

## [0.1.9] - 2026-12-14

### Docs

- docs: compute the MCP script path instead of a placeholder to paste ([#15](https://github.com/addaix/aw_agents/pull/15))

## [0.1.2] - 2026-05-18

- test(download): pass explicit tmp_path to list_downloads test
- ci: migrate old CI to uv (wads-migrate setup-to-pyproject + ci-to-uv); drop legacy setup.cfg/setup.py
- 0.1.1:
- Initial commit

### Added

- feat: Enhance download extension handling and filename sanitization
- feat: Add Download Agent with context-aware naming and intelligent link handling
- feat: CI

### Fixed

- fix: more broken aw_agents.download imports (-> aw_agents.agents.download)
- fix: forward-reference annotations + correct test import path

## [0.1.0] - 2025-01-04

### Added
- Initial release of aw-agents
- `AgentBase` protocol for building agents
- `MCPAdapter` for Claude Desktop integration
- `OpenAPIAdapter` for ChatGPT Custom GPT integration
- `DownloadAgent` with smart content downloading
  - Landing page detection
  - Context-aware file naming
  - Special handling for GitHub, HuggingFace, Kaggle
  - Multiple content type support
- Deployment scripts for MCP and API servers
- Comprehensive documentation and examples

### Framework Features
- Unified tool execution interface
- Standard result format (`ToolExecutionResult`)
- JSON schema helpers for tool parameters
- Automatic adapter generation
- Support for multiple agent deployment modes

### Download Agent Features
- Smart URL resolution
- Automatic file extension detection
- graze integration for caching
- Batch download support
- File listing capabilities
