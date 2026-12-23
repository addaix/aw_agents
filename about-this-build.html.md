# About this build

This documentation was built on **2026-12-23 07:02 UTC** from commit f64695a on branch main, for **aw_agents 0.1.10** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.10) is behind the latest release on PyPI (0.1.11): `pip install aw_agents` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | f64695ab05dd5b7e55336d73dd93e2b19f3d2d21 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/aw_agents      |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/aw_agents                                                              |
| Run          | 51271255257                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | f64695ab05dd5b7e55336d73dd93e2b19f3d2d21 (in the history of the built commit) |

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

Latest release: 0.1.11, newer than the documented version (0.1.10).

## Reproduce

```bash
git clone https://github.com/addaix/aw_agents && cd aw_agents
git checkout f64695ab05dd5b7e55336d73dd93e2b19f3d2d21
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
