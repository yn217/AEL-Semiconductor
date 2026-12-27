# 50 §9.4 / #368
The address-space Viewer exposes each overlap's decode and error-spec anchors, including the second and later regions. It rejects mismatched profiles, disables stale access links and closes the dialog before opening source. Anchor lookup uses the shared window-aware source resolver.

Executed tests/address_space.test.mjs and tests/workbench_address_space_browser.cjs. The browser test uses an isolated two-region fixture and verifies the second decode link. Live project decode/error-spec metadata remains dependent on explicit source records.
