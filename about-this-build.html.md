# About this build

This documentation was built on **2026-12-14 17:24 UTC** from commit 5b62a13 on branch main, for **aw_agents 0.1.8** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.8) is behind the latest release on PyPI (0.1.9): `pip install aw_agents` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 5b62a132eaa7186b05188b7f6bc51b507cbee245 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/aw_agents      |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/aw_agents                                                              |
| Run          | 49346699944                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 5b62a132eaa7186b05188b7f6bc51b507cbee245 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.26  |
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

Latest release: 0.1.9, newer than the documented version (0.1.8).

## Reproduce

```bash
git clone https://github.com/addaix/aw_agents && cd aw_agents
git checkout 5b62a132eaa7186b05188b7f6bc51b507cbee245
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
