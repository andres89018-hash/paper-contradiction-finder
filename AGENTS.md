# AGENTS.md

- **Stack**: Python >=3.9, stdlib only (0 external deps), Apache-2.0 (`Andrés Valero`, `2026`).
- **Layout**: `src/paperdiff/` (`analyzer.py`, `prompt_builder.py`, `cli.py`, `__main__.py`), `examples/papers/`, `tests/test_paperdiff.py`, `.github/workflows/ci.yml`.
- **CLI**: `paperdiff scan <dir> [--json] [--report out.md]` | `paperdiff prompt <dir>`.
- **Tests**: `PYTHONPATH=src python -m unittest discover -s tests -v`
- **Rules**: Keep 0 external dependencies; preserve quantitative extraction (`%`, `n=`, `p-value`, effect direction) and contradiction/gap detection.
