# About this build

This documentation was built on **2026-12-24 17:39 UTC** from commit 125bd4c on branch main, for **aw_agents 0.1.12** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.12) is behind the latest release on PyPI (0.1.13): `pip install aw_agents` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 125bd4cca71b2366790fdbfbdb2198a5126ba158 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/aw_agents      |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/aw_agents                                                              |
| Run          | 51635751251                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 125bd4cca71b2366790fdbfbdb2198a5126ba158 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme sphinxawesome_theme) |
| accent        | #006d6b                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.1.13, newer than the documented version (0.1.12).

## Reproduce

```bash
git clone https://github.com/addaix/aw_agents && cd aw_agents
git checkout 125bd4cca71b2366790fdbfbdb2198a5126ba158
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
