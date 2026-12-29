# C17 mixed checkpoint evidence

Baseline commit `38d57263165eae38b0d65f4b03c76295da3dd208`.
Windows, Python 3.10.9, headless Microsoft Edge, 2560 × 1440.

`python -B tests/browser_mixed_checkpoint_evidence.py` passed.
The isolated copy of the FIFO project contains simulated imported records for
current PASS/FAIL/not-run, stale, another profile, and synthetic DEMO. No EDA
tool was executed. The browser opens each checkpoint, checks its displayed
state and the other-profile detail, then checks the collapsed labels together.

The dark and light images show the collapsed state labels. The profile detail
image shows the expanded record. Independent acceptance and other platforms
remain unverified.
