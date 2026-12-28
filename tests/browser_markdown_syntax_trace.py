"""Verify a selected source span inside normally hidden Markdown syntax."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--table", action="store_true")
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        project = Path(folder) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        # The isolated test anchor points at the existing heading marker.
        path = project / ".sael/anchors/ANC-SPEC-003-A.json"
        anchor = json.loads(path.read_text(encoding="utf8"))
        line, start, end, text = (12, 2, 5, "---") if args.table else (38, 1, 4, "###")
        anchor["snapshot"]["span"] = dict(startLine=line, startColumn=start, endLine=line, endColumn=end)
        anchor["locator"]["textHash"] = hashlib.sha256(text.encode("utf8")).hexdigest()
        path.write_text(json.dumps(anchor, ensure_ascii=False, indent=2), encoding="utf8")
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
                    selected = page.locator("#spec .md-source-syntax-line mark" if args.table else
                                            "#spec .md-syntax-selected mark")
                    expect(selected).to_have_text(text)
                    expect(selected).to_be_visible()
                    if args.out:
                        kind = "table" if args.table else "heading"
                        page.screenshot(path=str(args.out / f"markdown-{kind}-{theme}.png"))
                    page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    main()
