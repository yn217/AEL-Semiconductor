"""Verify reverse navigation on an imported run and coverage fixture."""
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit import test_link_reconciliation as fixtures
import serve


def main():
    fixture = fixtures.ResultAndCoverageLinkTest()
    fixture.build()
    try:
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = fixture.root
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 900})
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.locator('#jump option').first.wait_for(state='attached')
                page.get_by_role('button', name='成果物逆引き').click()
                dialog = page.get_by_role('dialog', name='成果物から関連要求を逆引き')
                field = dialog.locator('input')
                for target in ('ART-COV', 'EV-R1', 'VP-FIFO-003-01'):
                    field.fill(target)
                    dialog.get_by_role('button', name='逆引き', exact=True).click()
                    expect(dialog.get_by_role('status')).to_contain_text(target, timeout=15000)
                    expect(dialog.get_by_role('button', name='REQ-FIFO-003-A')).to_be_visible()
                    expect(dialog.get_by_role('button', name='REQ-FIFO-003-B')).to_be_visible()
                dialog.get_by_role('button', name='REQ-FIFO-003-B').click()
                expect(page.locator('#jump')).to_have_value('REQ-FIFO-003-B')
                page.get_by_role('button', name='要求の関連成果物').click()
                forward = page.get_by_role('dialog', name='要求の関連成果物')
                expect(forward.get_by_role('status')).to_contain_text('REQ-FIFO-003-B')
                texts = []
                while True:
                    texts.append(forward.inner_text())
                    next_page = forward.get_by_role('button', name='次へ')
                    if next_page.is_disabled():
                        break
                    next_page.click()
                    expect(forward.get_by_role('status')).not_to_contain_text('取得中…')
                combined = '\n'.join(texts)
                self_checks = ('ART-COV', 'EV-R1', 'VP-FIFO-003-01', 'ART-RTL', 'ART-SVA')
                for value in self_checks:
                    assert value in combined, value
                forward.get_by_role('button', name='閉じる').click()
            finally:
                browser.close()
                server.shutdown()
                thread.join(timeout=5)
    finally:
        fixture.doCleanups()


if __name__ == '__main__':
    main()
