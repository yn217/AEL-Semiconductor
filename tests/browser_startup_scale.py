"""Measure navigation to hydrated comparison on a running local scale server."""
import argparse
from contextlib import nullcontext
import json
import platform
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit
from urllib.request import urlopen

from workbench_scale import summarize


def measure(url, samples, channel, playwright_instance=None):
    from playwright.sync_api import sync_playwright
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Use a local HTTP server")
    if samples < 1:
        raise ValueError("samples must be positive")
    base = f"{parsed.scheme}://{parsed.netloc}"
    deadline = monotonic() + 600
    while True:
        with urlopen(base + "/api/snapshot", timeout=120) as response:
            data = json.load(response)
            if response.status == 200 and "snapshotId" in data:
                snapshot = data["snapshotId"]
                break
        if monotonic() >= deadline:
            raise TimeoutError("Published snapshot did not become available")
        sleep(1)
    del data
    values, failures = [], []
    with (nullcontext(playwright_instance) if playwright_instance else sync_playwright()) as playwright:
        browser = playwright.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
        try:
            context = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            for index in range(samples):
                page = context.new_page()
                try:
                    page.goto(base + "/?metrics=1", wait_until="domcontentloaded", timeout=120000)
                    deadline = monotonic() + 20
                    while True:
                        mark = page.evaluate("performance.getEntriesByName('sael-interactive-ready','mark')[0]?.startTime ?? null")
                        if mark is not None:
                            values.append(mark)
                            break
                        if monotonic() > deadline:
                            failures.append({"sample": index + 1, "notice": page.locator("#notice").inner_text()})
                            break
                        page.wait_for_timeout(20)
                except Exception as error:
                    failures.append({"sample": index + 1, "error": str(error)})
                finally:
                    page.close()
            return {"snapshotId": snapshot, "browser": browser.version, "channel": channel,
                    "os": platform.platform(), "viewport": [1920, 1080], "devicePixelRatio": 1,
                    "scope": "Fresh pages in one context; warm browser and published index permitted. Navigation to hydrated two-pane readiness.",
                    "attempts": samples, "failures": failures, "summary": summarize(values) if values else None,
                    "rawMs": values}
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--channel")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = measure(args.url, args.samples, args.channel)
    report = json.dumps(result, indent=2, ensure_ascii=False)
    if args.report:
        args.report.write_text(report + "\n", encoding="utf8")
    print(report)
    raise SystemExit(bool(result["failures"]))
