# Interaction status and export

Baseline `fcc38221c7b48a5edc07c4dc8225559140d31594`.
Windows, Python 3.10.9, headless Microsoft Edge, 1920 × 1080.

`python -B tests/browser_interaction_status_export.py` passed.
The test uses an isolated FIFO copy with one deliberately missing expected
value. It selects the execution filter by keyboard, filters specification gaps,
opens the matching pair, and compares the CSV and JSON rows. The file picker
is stubbed to inspect the actual exported chunks. Images show the filtered
workbench in dark and light themes.

The fixture has no executed verification results. Current FAIL and stale
classification are covered by the focused backend test
`test_execution_axis_in_pages_and_filter`. Independent acceptance and other
platforms remain unverified.
