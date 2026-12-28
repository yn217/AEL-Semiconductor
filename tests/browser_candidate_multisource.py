"""Capture multi-range comparison using real FIFO source in an isolated test copy."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        project = Path(folder) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        # Only the isolated fixture adds a second source range. Both anchors
        # already resolve to adjacent portions of the original FIFO paragraph.
        path = project / ".sael/requirements/REQ-FIFO-003-A.json"
        requirement = json.loads(path.read_text(encoding="utf8"))
        requirement["sourceAnchors"].append("ANC-SPEC-003-B")
        path.write_text(json.dumps(requirement, ensure_ascii=False, indent=2), encoding="utf8")
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                for theme in ("dark", "light"):
                    page = browser.new_page(viewport={"width": 1920, "height": 1080})
                    page.goto(url)
                    page.locator("#spec .raw").first.wait_for(state="attached", timeout=60000)
                    if theme == "light":
                        page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open = true")
                        page.locator("#theme").click()
                    page.locator("#jump").select_option("REQ-FIFO-003-A")
                    page.locator("#spec-trace-open").click()
                    dialog = page.locator("#source-search")
                    dialog.locator("[data-trace] [name=module]").fill("sync_fifo")
                    dialog.get_by_role("button", name="対応候補を検索").click()
                    dialog.get_by_role("button", name="条件を読むRTLを探す · AC-01").click()
                    dialog.get_by_role("button", name="並べて確認").first.click()
                    compare = dialog.locator(".candidate-compare")
                    expect(compare.locator(".candidate-secondary").first).to_be_visible()
                    expect(compare.locator(".candidate-compare-columns section").first.locator("pre mark").first).to_be_visible()
                    expect(compare.locator(".candidate-compare-columns section").nth(1).locator("pre mark").first).to_be_visible()
                    page.screenshot(path=str(args.out / f"fifo-multirange-{theme}.png"))
                    page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    main()
