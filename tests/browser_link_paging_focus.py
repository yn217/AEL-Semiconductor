"""Keyboard focus survives paging a requirement with over 100 source anchors."""
import json
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        metadata = project / '.sael'
        anchor = json.loads((metadata / 'anchors/ANC-RTL-WR-GUARD.json').read_text(encoding='utf8'))
        trace_path = metadata / 'traces/TR-RTL-003-C.json'
        trace = json.loads(trace_path.read_text(encoding='utf8'))
        for i in range(105):
            ident = f'ANC-RTL-PAGE-{i:03}'
            (metadata / 'anchors' / (ident + '.json')).write_text(
                json.dumps(dict(anchor, id=ident, title=ident)), encoding='utf8')
            trace['anchors'].append(dict(anchorId=ident, role='implementation', order=i + 2))
        trace_path.write_text(json.dumps(trace), encoding='utf8')
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 900})
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-003-C"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-003-C')
                page.locator('#right-kind').select_option('rtl')
                next_button = page.locator('#links [data-link-page="1"]')
                expect(next_button).to_be_enabled(timeout=30000)
                next_button.focus()
                page.keyboard.press('Enter')
                previous = page.locator('#links [data-link-page="-1"]')
                expect(previous).to_be_focused(timeout=30000)
                if args.screenshots:
                    args.screenshots.mkdir(parents=True, exist_ok=True)
                    for theme in ('dark', 'light'):
                        if theme == 'light':
                            page.locator('header details').filter(has_text='表示').locator('summary').click()
                            page.locator('#theme').click()
                            page.locator('header details').filter(has_text='表示').locator('summary').click()
                        page.screenshot(path=str(args.screenshots / f'link-paging-{theme}.png'))
                    previous.focus()
                page.keyboard.press('Enter')
                expect(page.locator('#links [data-link-page="1"]')).to_be_focused(timeout=30000)
            finally:
                browser.close()


if __name__ == '__main__':
    main()
