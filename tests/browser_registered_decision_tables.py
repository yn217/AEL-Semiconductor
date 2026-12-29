"""Registered decision tables are selectable in the real workbench."""
import copy
import json
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    cases = json.loads((ROOT / 'tests/contracts/combination-schema-cases.json').read_text('utf8'))['cases']
    table = copy.deepcopy(next(c['record'] for c in cases if c['valid'] and c['record']['kind'] == 'DecisionTable'))
    second = copy.deepcopy(table)
    second['id'] = 'DT-SECOND'
    with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = ROOT / 'examples/sync_fifo'
        server.state = serve.State(server)
        server.state.refresh()
        # Register synthetic records in this isolated server instance only.
        model = server.state.versions[0]
        model.by_kind['DecisionTable'].extend([table, second])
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
                    picker = dialog.locator('[data-table-select]')
                    expect(picker.locator('option')).to_have_count(2, timeout=30000)
                    picker.select_option('DT-SECOND')
                    expect(dialog.locator('tbody tr[data-case-id]').first).to_be_visible(timeout=30000)
                    expect(dialog.locator('[data-edit]')).to_be_disabled()
                    expect(picker).to_have_value('DT-SECOND')
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
