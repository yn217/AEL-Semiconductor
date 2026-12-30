# Python compatibility imports

`python/` contains aliases for the historical top-level module names. The
implementations live under `src/sael/`. New code should import from `sael`
directly.

The repository launchers and package installation support these aliases.
For standalone scripts importing a legacy name before importing `sael`, use
an editable installation (`python -m pip install -e .`) or put both `src`
and `compat/python` on `PYTHONPATH`.

Run package-based tests from the repository root, for example
`python -m unittest tests.unit.test_semantic_fixture`.
