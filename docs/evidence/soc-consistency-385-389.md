# SoC consistency integration (#385–389)

The read-only hierarchy action loads a project-local candidate at
analysis/soc-consistency.json. The file contains snapshotId, profileId and
cases. Each case has id, contract (expanded Core input), ctx, optional anchors
and hierarchyPaths. An optional explorationContract is evaluated by the
existing 33–35 exploration logic. Anchor entries name anchorId, instanceRef and
role. Resolved anchors open through the common source viewer. A changed pin
returns no current results.

Missing segments are unknown. Explicit empty lists declare no entries.
Candidate files are supplied by the project owner and are not generated from
RTL. This is a candidate interface, pending contract review.

Targeted checks
- python -B -m unittest discover -s tests/unit -p test_soc_consistency.py
  (39 tests, 2 pre-existing expected failures)
- python -B -m unittest discover -s tests/acceptance -p test_soc_consistency_389.py
  (2 passed)
- node tests/workbench_soc_consistency_browser.cjs (Chromium renderer fixture passed)

Live source navigation requires actual registered anchors in the project.
Independent acceptance and full-suite verification remain pending.
