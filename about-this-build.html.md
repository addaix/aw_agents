# About this build

This documentation was built on **2026-12-23 13:18 UTC** from commit 5933e9b on branch main, for **aw_agents 0.1.11** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.11) is behind the latest release on PyPI (0.1.12): `pip install aw_agents` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 5933e9bea56d65dd6954a641300210a3df56380d |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/aw_agents      |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/aw_agents                                                              |
| Run          | 51341352369                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 5933e9bea56d65dd6954a641300210a3df56380d (in the history of the built commit) |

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

Latest release: 0.1.12, newer than the documented version (0.1.11).

## Reproduce

```bash
git clone https://github.com/addaix/aw_agents && cd aw_agents
git checkout 5933e9bea56d65dd6954a641300210a3df56380d
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
