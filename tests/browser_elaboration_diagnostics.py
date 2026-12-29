"""#173: display actual failed elaboration diagnostics in both themes."""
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
    output = ROOT / 'evidence/browser/elaboration-diagnostics'
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fixture'
        shutil.copytree(ROOT / 'examples/sync_fifo', project)
        rtl = project / 'rtl/sync_fifo.sv'
        text = rtl.read_text(encoding='utf-8')
        pos = text.rfind('endmodule')
        rtl.write_text(text[:pos] + '\nimport missing_pkg::*;\n'
                       'if (0) begin : unused_branch wire ignored_signal; end\n' + text[pos:], encoding='utf-8')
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
                        for light in (False, True):
                            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                            page.goto(f'http://127.0.0.1:{server.server_port}/')
                            if light:
                                menu = page.locator('details:has(#theme)')
                                menu.locator('summary').click()
                                page.locator('#theme').click()
                                if menu.evaluate('el => el.open'):
                                    menu.locator('summary').click()
                            page.locator('details:has(#aux-toggle) > summary').click()
                            page.get_by_role('button', name='プロファイル階層').click()
                            page.get_by_role('button', name='sync_fifo の周辺階層').click()
                            page.get_by_role('button', name='プロファイル展開階層').click()
                            missing = page.get_by_text('未解決の参照', exact=False).first
                            expect(missing).to_be_visible(timeout=60000)
                            missing.click()
                            expect(page.get_by_text("package 'missing_pkg' が未解決")).to_be_visible()
                            branch = page.get_by_text('非選択の枝', exact=False).first
                            branch.click()
                            expect(page.get_by_text('unused_branch', exact=False).first).to_be_visible()
                            page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                            page.close()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
