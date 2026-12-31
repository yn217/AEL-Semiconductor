"""Verify successive axis edits and their saved differences in the Workbench."""
from pathlib import Path
import os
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
        source = project / 'analysis/decision-table-preview.json'
        original = source.read_bytes()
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
                        page = browser.new_page()
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details:has(#decision-preview-open) > summary').click()
                        page.locator('#decision-preview-open').click()
                        dialog = page.get_by_role('dialog', name='決定表の候補評価')
                        expect(dialog.locator('tbody tr').first).to_be_visible(timeout=30000)
                        editor = page.get_by_role('dialog', name='決定表のローカル候補編集')
                        evidence = os.environ.get('SAEL_UI_EVIDENCE')
                        if evidence:
                            output = Path(evidence)
                            output.mkdir(parents=True, exist_ok=True)
                            dialog.locator('[data-edit]').click()
                            expect(editor).to_be_visible()
                            page.screenshot(path=str(output / 'decision-editor-dark.png'))
                            editor.locator('[data-close]').click()
                            dialog.locator('[data-close]').click()
                            menu = page.locator('details:has(#theme)')
                            if not menu.evaluate('el => el.open'):
                                menu.locator('summary').click()
                            page.locator('#theme').click()
                            if menu.evaluate('el => el.open'):
                                menu.locator('summary').click()
                            page.locator('details:has(#decision-preview-open) > summary').click()
                            page.locator('#decision-preview-open').click()
                            expect(dialog.locator('tbody tr').first).to_be_visible(timeout=30000)
                            dialog.locator('[data-edit]').click()
                            expect(editor).to_be_visible()
                            page.screenshot(path=str(output / 'decision-editor-light.png'))
                            editor.locator('[data-close]').click()
                        for add in (True, False):
                            dialog.locator('[data-edit]').click()
                            partitions = editor.locator('[data-editor-form] textarea').first
                            expect(partitions).to_be_visible()
                            values = partitions.input_value().splitlines()
                            if add:
                                values.append('extra')
                            else:
                                values.remove('extra')
                            partitions.fill('\n'.join(values))
                            editor.locator('[data-reason]').fill('Add partition' if add else 'Remove partition')
                            editor.locator('[data-save]').click()
                            expect(editor).not_to_be_visible()
                        dialog.locator('[data-diff]').click()
                        diff = page.get_by_role('dialog', name='決定表候補の差分')
                        previous = diff.locator('details').filter(has_text='前候補版 1 → 2 の差分').first
                        expect(previous).to_be_visible()
                        previous.locator(':scope > summary').click()
                        expect(previous).to_contain_text('extra')
                        assert source.read_bytes() == original
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
