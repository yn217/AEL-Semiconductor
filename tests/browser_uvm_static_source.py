"""REM-038: static UVM inventory opens the real source without claiming a run."""
import json
import hashlib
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
        shutil.copy(ROOT / 'tests/fixtures/uvm_bus_example.sv', project / 'verif/bus.sv')
        artifact = project / '.sael/artifacts/ART-RTL.json'
        data = json.loads(artifact.read_text(encoding='utf8'))
        data.update(id='ART-UVM', artifactKind='uvm', path='verif/bus.sv', title='bus.sv',
                    contentHash=hashlib.sha256((project / 'verif/bus.sv').read_bytes()).hexdigest())
        (artifact.parent / 'ART-UVM.json').write_text(json.dumps(data), encoding='utf8')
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
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
                        page.on('response', lambda response: errors.append(f'{response.status} {response.url}')
                                if response.status >= 400 else None)
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        try:
                            page.locator('details:has(#uvm-structure-open) > summary').click(timeout=10000)
                        except Exception as exc:
                            raise AssertionError(f'page errors: {errors}; status: {page.locator("#status").inner_text()}') from exc
                        dialog = page.get_by_role('dialog', name='UVM 構造')
                        for kind, search, expected_line in [('class', 'bus_base_seq', 11),
                                ('covergroup', 'cg_addr', 40), ('coverpoint', 'addr[3:0]', 41),
                                ('macro', 'uvm_do', 15)]:
                            page.locator('details:has(#uvm-structure-open)').last.evaluate('(menu) => menu.open=true')
                            page.locator('#uvm-structure-open').click()
                            dialog.locator('[data-kind]').select_option(kind)
                            dialog.locator('[data-search]').fill(search)
                            card = dialog.locator('[data-rows] article').filter(has_text=search).first
                            expect(card).to_be_visible(timeout=30000)
                            expect(dialog).to_contain_text('マクロは未展開です')
                            page.evaluate("window.uvmJump=null;window.addEventListener('sael:source-jump',e=>window.uvmJump=e.detail,{once:true})")
                            card.get_by_role('button', name='原文へ').click()
                            jump = page.evaluate('window.uvmJump')
                            assert jump['artifact'] == 'ART-UVM' and jump['span']['startLine'] == expected_line, jump
                            expect(page.locator('#rtl mark').filter(has_text=search).first).to_be_visible(timeout=15000)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
