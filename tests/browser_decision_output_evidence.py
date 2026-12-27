"""Exercise output-specific rule evidence in a local FIFO fixture."""
import copy
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        path = project / 'analysis/decision-table-preview.json'
        table = json.loads(path.read_text(encoding='utf8'))
        rule = copy.deepcopy(table['rules'][0])
        rule['id'] = 'OUTPUT-CONFLICT'
        rule['selector']['occ'] = ['full']
        rule['expectations']['wr_accept']['value']['value'] = '1'
        table['rules'].append(rule)
        path.write_text(json.dumps(table, ensure_ascii=False), encoding='utf8')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1600, 'height': 900})
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details:has(#decision-preview-open) > summary').click()
                        page.locator('#decision-preview-open').click()
                        dialog = page.get_by_role('dialog', name='決定表の候補評価')
                        row = dialog.locator('tbody tr').filter(has=page.locator('td:text-is("full")')).filter(
                            has=page.locator('td:text-is("0")')).first
                        row.locator('td button').first.click(timeout=30000)
                        dialog.get_by_role('button', name='この出力の規則・根拠を比較').click()
                        comparison = page.get_by_role('dialog', name='適用規則の比較')
                        cards = comparison.locator('[data-cards] section')
                        expect(cards).to_have_count(2)
                        expect(cards.first.locator('pre').first).to_contain_text('wr_accept')
                        out = ROOT / 'docs/screenshots/decision-output-evidence'
                        out.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(out / 'dark.png'))
                        comparison.locator('[data-close]').click()
                        dialog.locator('[data-close]').click()
                        theme = page.locator('#theme')
                        menu = page.locator('details.command-menu').filter(has=theme)
                        if not menu.evaluate('e => e.open'):
                            menu.locator('summary').click()
                        theme.click()
                        commands = page.locator('details:has(#decision-preview-open)')
                        if not commands.evaluate('e => e.open'):
                            commands.locator('summary').click()
                        page.locator('#decision-preview-open').click()
                        row = dialog.locator('tbody tr').filter(has=page.locator('td:text-is("full")')).filter(
                            has=page.locator('td:text-is("0")')).first
                        row.locator('td button').first.click()
                        dialog.get_by_role('button', name='この出力の規則・根拠を比較').click()
                        expect(cards).to_have_count(2)
                        page.screenshot(path=str(out / 'light.png'))
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
