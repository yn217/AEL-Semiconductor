"""#172: compare the selected instance even when it is beyond the first page."""
import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sael
import serve


def main(evidence=None):
    with TemporaryDirectory() as folder:
        project = Path(folder)
        (project / 'rtl').mkdir()
        (project / 'specs').mkdir()
        instances = '\n'.join(f'  leaf #(.WIDTH({8 if i < 10 else 16})) u{i}();' for i in range(11))
        (project / 'rtl/top.sv').write_text(
            'module leaf #(parameter int WIDTH=8)(input logic [WIDTH-1:0] a, output logic [WIDTH-1:0] y);\n'
            'assign y=a; endmodule\nmodule top;\n' + instances + '\nendmodule\n', encoding='utf8')
        (project / 'specs/top.md').write_text('# Width fixture\n', encoding='utf8')
        result, code = sael.execute(sael.parse(['init', '--root', str(project), '--spec', 'specs/top.md',
            '--rtl', 'rtl/top.sv', '--top', 'top', '--no-requirements']))
        assert code == 0, result
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project, server.profile = project, None
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        def open_comparison():
                            page.locator('details:has(#aux-toggle) > summary').click()
                            page.get_by_role('button', name='プロファイル階層').click()
                            page.get_by_role('button', name='top の周辺階層').click()
                            page.get_by_role('button', name='プロファイル展開階層').click()
                            dialog = page.get_by_role('dialog', name='プロファイル階層')
                            row = dialog.locator('details').filter(has=page.locator('summary', has_text='top.u10 · leaf')).first
                            try:
                                row.locator('summary').click(timeout=20000)
                            except Exception:
                                print('Hierarchy:', dialog.inner_text()[:2500], flush=True)
                                raise
                            row.get_by_role('button', name='同一定義のインスタンスを比較').click()
                            return dialog, row
                        dialog, row = open_comparison()
                        table = row.locator('table')
                        expect(table.locator('th[aria-current=true]')).to_contain_text('top.u10')
                        expect(table.locator('tr').filter(has_text='port width a')).to_contain_text('16')
                        expect(table.locator('tr').filter(has_text='port direction a')).to_contain_text('input')
                        row.get_by_role('button', name='前の比較').click()
                        expect(table.locator('th[aria-current=true]')).to_have_count(0)
                        row.get_by_role('button', name='選択インスタンスへ').click()
                        expect(table.locator('th[aria-current=true]')).to_contain_text('top.u10')
                        if evidence:
                            evidence.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(evidence / 'dark.png'))
                            dialog.press('Escape')
                            page.locator('[data-command-menu] > summary:text-is("表示")').click(); page.locator('#theme').click()
                            dialog, row = open_comparison()
                            expect(row.locator('th[aria-current=true]')).to_contain_text('top.u10')
                            page.screenshot(path=str(evidence / 'light.png'))
                        print('PASS: selected width-16 instance opens its comparison page and can be revisited')
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path)
    main(parser.parse_args().evidence)
