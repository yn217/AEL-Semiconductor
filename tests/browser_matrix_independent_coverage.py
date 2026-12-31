"""Verify independent coverage and execution columns in the mixed fixture."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit.test_matrix_independent_coverage import build_coverage_mixed
import serve


def main():
    with TemporaryDirectory() as directory:
        project = build_coverage_mixed(directory)
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 900})
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.locator('details:has(#matrix-open) > summary').click()
                page.locator('#matrix-open').click()
                dialog = page.get_by_role('dialog', name='検証マトリクス')
                expect(dialog.get_by_text('チェックポイント評価', exact=False)).to_be_visible(timeout=15000)
                expect(dialog.get_by_text('記録 PASS の証跡監査', exact=False)).to_be_visible(timeout=15000)
                expect(dialog.get_by_text('分母未確定', exact=False).first).to_be_visible(timeout=15000)
                expect(dialog.get_by_text('登録パタンの現行実行記録', exact=False)).to_be_visible(timeout=15000)
                if os.environ.get('SAEL_SCREENSHOT_DIR'):
                    directory = Path(os.environ['SAEL_SCREENSHOT_DIR'])
                    directory.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(directory / 'matrix-dark.png'))
                    page.keyboard.press('Escape')
                    theme = page.locator('#theme')
                    menu = page.locator('details.command-menu').filter(has=theme)
                    if not menu.evaluate('e => e.open'):
                        menu.locator('summary').click()
                    theme.click()
                    page.locator('details:has(#matrix-open) > summary').click()
                    page.locator('#matrix-open').click()
                    expect(dialog.get_by_text('チェックポイント評価', exact=False)).to_be_visible(timeout=15000)
                    page.screenshot(path=str(directory / 'matrix-light.png'))
                dialog.get_by_role('searchbox').fill('OB-003-01-02')
                row = dialog.locator('tbody tr').filter(has_text='OB-003-01-02').first
                expect(row).to_contain_text('run-mixed', timeout=15000)
                expect(row).to_contain_text('CP-02 FAIL')
                row.get_by_text('1 件（要求単位）').click()
                expect(row).to_contain_text('run-mixed · ART-COV-MIX · bins 3/4 (75%)')
                expect(row).to_contain_text('観測未リンク')
                expect(row).not_to_contain_text('bins 4/4')
                dialog.get_by_text('複数状態で絞る').click()
                dialog.get_by_label('パターン候補のみ', exact=True).check()
                dialog.get_by_label('FAIL 記録', exact=True).check()
                expect(row).to_contain_text('CP-02 FAIL')
                dialog.get_by_label('状態の一致条件').select_option('any')
                dialog.get_by_role('button', name='複数条件を解除').click()
            finally:
                browser.close()
                server.shutdown()
                thread.join(timeout=5)


if __name__ == '__main__':
    main()

