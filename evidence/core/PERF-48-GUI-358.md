# 48 §9.4 / #358
The performance contract view draws transaction intervals from exact decimal timestamps. Open or reversed intervals have no bar. Budget, distribution and stall judgments remain Core-provided. Reload clears the previous selection. Explicit anchors support reverse lookup.

Executed tests/performance_timeline_segments.test.mjs, tests/fixtures/performance_navigation_359.mjs and tests/workbench_performance_contract_browser.cjs using Chromium and Playwright. The browser test found an absent evaluation-window element and an optional-window API issue, both corrected. The successful browser run covers the recorded candidate fixture.
