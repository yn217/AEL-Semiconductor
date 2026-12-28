# Chiplet exploration and Viewer (#382–384)

The candidate fixture exposes six exploration axes, explicitly distinguishes
unknown, unexplored, registered and excluded states, and maps registrations to
declared obligations. Registration is not execution or approval.

The version-pinned Viewer loads the Core result with the local session header.
The Chromium fixture verifies navigation to the tool, mismatched pins, axis
states, link and log display. Its demo anchors are not product source evidence.

Targeted commands
- python -B -m unittest discover -s tests/acceptance -p test_chiplet_384.py
- node tests/workbench_chiplet_contract_browser.cjs

The four acceptance tests and Chromium fixture passed. AT-04 live source
navigation still requires a project with resolvable source and RTL anchors.
No full suite or physical measurement was run.
