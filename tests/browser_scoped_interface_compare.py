"""Exercise the scoped IP candidate comparison in an isolated local project."""
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from playwright.sync_api import sync_playwright, expect
from browser_spec_edit_review import open_command


def main():
    with TemporaryDirectory() as tmp:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'fifo',
                                  ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        for name, direction in (('producer', 'out'), ('consumer', 'in')):
            doc = dict(identity=dict(snapshotId='S', profileId=name, instanceId='top.'+name, domain='clk'),
                       endpoint=dict(id='data', direction=direction, width=8))
            (project / (name+'.json')).write_text(json.dumps(doc), encoding='utf-8')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(headless=True, executable_path=os.environ.get('CHROMIUM_EXECUTABLE'),
                        channel=None if os.environ.get('CHROMIUM_EXECUTABLE') else 'msedge')
                    try:
                        page = browser.new_page(viewport={'width': 1440, 'height': 900})
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        open_command(page, 'IP別観点')
                        page.get_by_role('button', name='両IPの契約候補を比較').click()
                        dialog = page.get_by_role('dialog', name=None).filter(has_text='両IPの契約候補比較')
                        dialog.locator('[data-producer]').fill('producer.json')
                        dialog.locator('[data-consumer]').fill('consumer.json')
                        dialog.locator('[data-run]').click()
                        expect(dialog.locator('[data-status]')).to_contain_text('未承認')
                        expect(dialog.locator('[data-cards] section')).to_have_count(2)
                        expect(dialog.locator('[data-cards]')).to_contain_text('direction · 差分')
                        expect(dialog.locator('[data-findings]')).to_contain_text('cross_scope_domain_unconfirmed')
                        result = json.loads(dialog.locator('[data-result]').text_content())
                        assert result['producer']['identity']['profileId'] == 'producer'
                        assert result['approved'] is False
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
    print('Scoped interface browser: PASS')


if __name__ == '__main__':
    main()
