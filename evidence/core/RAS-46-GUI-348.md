# 46 §9.4 / #348
RAS comparison separates control and injection rows and shows target and run IDs. Responses are fenced by snapshot and profile. Reload clears previous results while fetching.

Executed tests/workbench_ras_contract_browser.cjs using installed Chromium and Playwright against the local server. The test opens the File menu, checks rendered rows against the read API and exercises a 409 response.
