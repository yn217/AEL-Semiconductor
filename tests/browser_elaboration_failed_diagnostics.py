"""#173: failed elaboration separates unresolved references and unselected branches."""
import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
import sael
import serve


def main(evidence=None):
    with TemporaryDirectory() as folder:
        project = Path(folder)
        (project / 'rtl').mkdir(); (project / 'specs').mkdir()
        rtl = project / 'rtl/top.sv'
        source = ('module top #(parameter int WIDTH=8)();\n'
                  'if (0) begin : unused_branch wire ignored; end\nendmodule\n')
        rtl.write_text(source, encoding='utf8')
        (project / 'specs/top.md').write_text('# Diagnostic fixture\n', encoding='utf8')
        result, code = sael.execute(sael.parse(['init', '--root', str(project), '--spec', 'specs/top.md',
            '--rtl', 'rtl/top.sv', '--top', 'top', '--no-requirements']))
        assert code == 0, result
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project, server.profile = project, None
            server.state = serve.State(server); server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                        page.goto(f'http://127.0.0.1:{server.server_port}/')

                        def open_hierarchy():
                            page.locator('details:has(#aux-toggle) > summary').click()
                            page.get_by_role('button', name='プロファイル階層').click()
                            page.get_by_role('button', name='top の周辺階層').click()
                            page.get_by_role('button', name='プロファイル展開階層').click()
                            return page.get_by_role('dialog', name='プロファイル階層')

                        dialog = open_hierarchy()
                        expect(dialog).to_contain_text('展開階層 · elaborated', timeout=60000)
                        dialog.press('Escape')
                        rtl.write_text(source.replace('if (0)', 'import missing_pkg::*;\nif (0)'), encoding='utf8')
                        config = project / 'sael.project.yaml'
                        data = json.loads(config.read_text(encoding='utf8'))
                        data['profiles'][0]['parameterOverrides']['WIDTH'] = '16'
                        config.write_text(json.dumps(data), encoding='utf8')
                        server.state.publish(model_loader.load(project))
                        page.reload()

                        def check_failed():
                            dialog = open_hierarchy()
                            expect(dialog).to_contain_text('前回の解析結果は無効', timeout=60000)
                            unresolved = dialog.locator('details').filter(has=page.locator('summary', has_text='未解決の参照')).first
                            branches = dialog.locator('details').filter(has=page.locator('summary', has_text='非選択の枝')).first
                            unresolved.locator('summary').click(); branches.locator('summary').click()
                            expect(unresolved).to_contain_text('missing_pkg')
                            expect(branches).to_contain_text('unused_branch')
                            expect(unresolved).not_to_contain_text('unused_branch')
                            expect(branches).not_to_contain_text('missing_pkg')
                            expect(dialog).not_to_contain_text('展開階層 · elaborated')
                            return dialog

                        dialog = check_failed()
                        if evidence:
                            evidence.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(evidence / 'dark.png'))
                            dialog.press('Escape')
                            page.get_by_text('表示', exact=True).click(); page.locator('#theme').click()
                            check_failed()
                            page.screenshot(path=str(evidence / 'light.png'))
                        print('PASS: profile invalidation and failed-job diagnostic separation')
                    finally:
                        browser.close()
            finally:
                server.shutdown(); thread.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path)
    main(parser.parse_args().evidence)
