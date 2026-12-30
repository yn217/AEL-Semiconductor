"""REM-032: distinct elaborated instances remain distinguishable in the viewer."""
import argparse
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import sael
import serve


def main(output=None):
    if output:
        output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        project = Path(folder)
        (project / 'rtl').mkdir()
        (project / 'specs').mkdir()
        shutil.copy(ROOT / 'examples/analysis_fixture/rtl/width_instances.sv', project / 'rtl/top.sv')
        (project / 'specs/top.md').write_text('# Width fixture\n', encoding='utf8')
        reply, code = sael.execute(sael.parse(['init', '--root', str(project), '--spec', 'specs/top.md',
            '--rtl', 'rtl/top.sv', '--top', 'top', '--no-requirements']))
        assert code == 0, reply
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
                                menu.locator('summary').click(); page.locator('#theme').click()
                                if menu.evaluate('el => el.open'): menu.locator('summary').click()
                            page.locator('details:has(#aux-toggle) > summary').click()
                            page.get_by_role('button', name='プロファイル階層').click()
                            page.get_by_role('button', name='top の周辺階層').click()
                            page.get_by_role('button', name='プロファイル展開階層').click()
                            for path, width in [('top.u8', 8), ('top.u16', 16)]:
                                row = page.get_by_role('dialog', name='プロファイル階層').locator('details').filter(has=page.locator('summary', has_text=path)).first
                                expect(row.locator('summary')).to_contain_text(f'WIDTH = {width}', timeout=60000)
                                row.locator('summary').click()
                                expect(row).to_contain_text(f'logic[{width - 1}:0]')
                            row.get_by_role('button', name='同一定義のインスタンスを比較').click()
                            table = row.locator('table')
                            expect(table).to_contain_text('top.u8')
                            expect(table).to_contain_text('top.u16')
                            expect(table).to_contain_text('port width a')
                            expect(table.locator('tr').filter(has_text='port width a')).to_contain_text('16')
                            expect(table.locator('tr').filter(has_text='port width a')).to_contain_text('8')
                            if output:
                                page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                            page.close()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path)
    main(parser.parse_args().evidence)
