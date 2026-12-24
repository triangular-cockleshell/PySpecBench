# PySpecBench

PySpecBench provides 40 [Python programming tasks](tasks/) (`P001`–`P040`) with functional tests, performance workloads, and static analysis.

Requires Python 3.11+. The original experiments used Python 3.13.6.

```sh
python -m pip install -r requirements.txt
```

## Evaluation

- **[Functional tests](functional_tests/)** — Provide a pytest fixture named `subject_factory`. The factory takes `(task_id, workdir)` and returns a context manager yielding `invoke(entrypoint, input_data, **kwargs)`. Follow the [adapter contract](functional_tests/conftest.py). For P025, forward subprocess stdout and stderr.
- **[Performance tests](performance_tests/)** — Select workloads with `profiles(task)` and validate each result with `check_result`. Use your own runner and exclude [preparation and validation](performance_tests/__init__.py) from timing.
- **[Static analysis](static_analysis/)** — Run `python -m static_analysis P001 SOURCE OUTPUT` for raw Ruff, Bandit, Pylint, and AST reports. SonarQube is optional.

`SOURCE` is a `.py` file or Python import root (e.g. `src/`). `OUTPUT` must be new or empty. In Ruff reports, paths after the temporary `static-analysis-*` directory are relative to the source root.
