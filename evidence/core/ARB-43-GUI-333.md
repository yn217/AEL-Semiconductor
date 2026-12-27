# 43 §9.4 / #333
The arbitration Viewer shows explicit eligibility and pointer-rule anchors as source navigation buttons for the current snapshot/profile. Stale results do not expose navigation. The shared anchor-jump handler resolves the source.

Executed tests/workbench_arbitration_contract_browser.cjs with installed Chromium and Playwright driver. DOM checks and anchor callback passed. The fixture exercises rendering; live project source resolution is not covered by this browser test.
