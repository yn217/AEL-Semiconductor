# Formal report project view (#416–418)

An optional project-local analysis/formal-report.json is read as a candidate
formal report. Snapshot and profile must match. The existing normalizer
preserves formal counterexample steps, domains, symbols, assumptions and
initial state. Simulation is a separate lane. No solver is launched.

Targeted check: python -B -m unittest discover -s tests/unit -p
test_formal_project_view.py (1 passed). Independent report validation remains
pending.
