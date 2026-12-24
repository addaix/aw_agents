# About this build

This documentation was built on **2026-12-24 17:42 UTC** from commit 539db5c on branch main, for **aw_agents 0.1.13** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 539db5c196fde88b3673ba316c0022595483d970 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/aw_agents      |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/aw_agents                                                              |
| Run          | 51636329841                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 539db5c196fde88b3673ba316c0022595483d970 (in the history of the built commit) |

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

Latest release: 0.1.13, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/addaix/aw_agents && cd aw_agents
git checkout 539db5c196fde88b3673ba316c0022595483d970
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
