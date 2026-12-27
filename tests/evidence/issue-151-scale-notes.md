# C24 scale observation

Source archive `57ea8b02186a102e43992e3be44ee6d0d5a0bf10` was extracted to a temporary directory. The report is `issue-151-scale-report.json`. Windows 10 19045, Python 3.10.9, headless Edge 159.0.4402.55, viewport 1920 × 1080. The generator produced 10,000 requirements, 50,000 traces and 50,000 synthetic approvals, with 1,000,000 RTL lines in the main artifact. The report records an unchanged source fingerprint. Other work was running on the same machine.

```powershell
python -B tests/generate_scale_project.py <new-project> --bundle-size 500 --benchmark-all-links
python -B tests/browser_scale.py <new-project> --allow-bundles --auto-follow --warm-selection --core-probe --selection-only --samples 30 --channel msedge --report <report.json>
```

The separate Core probe measured 30 first-pass and 30 reused windows. First-pass Core p50 was 2.08 ms and HTTP total p50 was 37.94 ms. The reuse pass had 30 wire-cache hits and HTTP total p50 was 15.86 ms. Approved browser Follow measured 30 first-pass and 30 reused selections. First-pass HTTP wait, transfer and render-remainder p50 were 12.8, 4.2 and 139.5 ms. Reuse p50 values were 3.7, 1.1 and 101.3 ms. Browser Resource Timing did not expose a window-Core duration for those 30 reuse samples. The separate probe must not be treated as per-selection Core timing. No explicit candidate click was included. The harness marks timing-only assessments unverified, and first pass does not imply cold process or disk cache.
