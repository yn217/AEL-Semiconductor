"""Exercise exact specification range navigation in the FIFO Workbench."""
from pathlib import Path
import argparse
import json
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp:
        project = Path(temp) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        # A synthetic multi-range requirement in the isolated browser fixture.
        requirement = project / '.sael/requirements/REQ-FIFO-003.json'
        record = json.loads(requirement.read_text(encoding='utf-8'))
        record['sourceAnchors'].extend(['ANC-SPEC-001', 'ANC-SPEC-002'])
        requirement.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 900})
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-003"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-003')
                expect(page.get_by_role('navigation', name='関連仕様範囲の移動')).to_be_hidden()
                page.get_by_role('button', name='関連仕様ファイル', exact=True).click()
                dialog = page.get_by_role('dialog', name='関連仕様ファイル')
                dialog.get_by_role('button', name='範囲一覧').first.click()
                dialog.locator('[data-results] button').first.click()
                nav = page.get_by_role('navigation', name='関連仕様範囲の移動')
                expect(nav).to_be_visible()
                expect(page.locator('#spec mark').first).to_be_visible()
                first_position = nav.locator('small').inner_text()
                next_range = nav.get_by_role('button', name='次の仕様範囲')
                expect(next_range).to_be_enabled()
                next_range.click()
                expect(nav.locator('small')).not_to_have_text(first_position)
                expect(nav.get_by_role('button', name='前の仕様範囲')).to_be_enabled()
                nav.get_by_role('button', name='前の仕様範囲').click()
                expect(nav.locator('small')).to_have_text(first_position)
                # Two clicks before the first request completes must both move.
                next_range.evaluate('button => { button.click(); button.click() }')
                expect(nav.locator('small')).to_contain_text('範囲 3 / 3')
                if args.out:
                    page.screenshot(path=str(args.out / 'ranges-dark.png'))
                    page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open = true')
                    page.locator('#theme').click()
                    page.screenshot(path=str(args.out / 'ranges-light.png'))
            finally:
                browser.close()


if __name__ == '__main__':
    main()
