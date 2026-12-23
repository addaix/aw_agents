# About this build

This documentation was built on **2026-12-23 02:36 UTC** from commit 1ec7b33 on branch main, for **aw_agents 0.1.9** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.9) is behind the latest release on PyPI (0.1.10): `pip install aw_agents` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 1ec7b33571a8dd596b8e1fd4a183ac37c58fbc7b |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/aw_agents      |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/aw_agents                                                              |
| Run          | 51229269494                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 1ec7b33571a8dd596b8e1fd4a183ac37c58fbc7b (in the history of the built commit) |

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

Latest release: 0.1.10, newer than the documented version (0.1.9).

## Reproduce

```bash
git clone https://github.com/addaix/aw_agents && cd aw_agents
git checkout 1ec7b33571a8dd596b8e1fd4a183ac37c58fbc7b
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
