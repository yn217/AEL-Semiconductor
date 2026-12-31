"""Exercise anchor reindex decisions through the Workbench on an isolated project."""
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews
import serve

ANCHOR = 'ANC-RTL-WR-ACCEPT'
TRACE = 'TR-RTL-003-A'
TEXT = 'assign wr_accept = rst_n && wr_en && !full;'


def main():
    with TemporaryDirectory() as tmp:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'fifo',
                                   ignore=shutil.ignore_patterns('.sael-cache', '*.sqlite3'))
        model = model_loader.load(project)
        digest = reviews.describe(model, model.records[TRACE])['targetDigest']
        reviews.write(project, model, '/api/v1/reviews', dict(profileId=model.profile,
            expectedSnapshotId=model.snapshot_id, targetId=TRACE, targetDigest=digest,
            decision='approved', reason='fixture'))
        model = model_loader.load(project)
        line = model.anchor_spans[ANCHOR]['startLine'] - 1
        rtl = project / 'rtl/sync_fifo.sv'
        original = rtl.read_text(encoding='utf8').splitlines()
        assert TEXT in original[line]
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server, sync_playwright() as pw:
            server.project, server.profile = project, 'default'
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 900})
                url = f'http://127.0.0.1:{server.server_port}/'
                for state, replacement in (
                    ('resolved', ['// inserted', '// inserted', original[line]]),
                    ('changed', [original[line].replace('!full', 'full')]),
                    ('ambiguous', [original[line], original[line]]),
                    ('missing', []),
                ):
                    lines = original[:line] + replacement + original[line + 1:]
                    rtl.write_text('\n'.join(lines) + '\n', encoding='utf8', newline='')
                    current = server.state.refresh(verify=True)
                    decision = reviews.describe(current, current.records[TRACE])
                    assert decision['reviewState'] == ('approved' if state == 'resolved' else 'stale'), (state, decision)
                    if state == 'resolved':
                        assert current.anchor_spans[ANCHOR]['startLine'] == line + 3
                    if state != 'resolved':
                        assert not decision['canApprove']
                        assert any(d['entityId'] == ANCHOR and d['message'].endswith('Unresolved anchor: ' + state)
                                   for d in current.diagnostics)
                    page.goto(url)
                    page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
                    page.locator('#jump').select_option('REQ-FIFO-003-A')
                    page.locator('#right-kind').select_option('rtl')
                    page.wait_for_function("document.querySelector('#links').dataset.owner === 'REQ-FIFO-003-A'")
                    link = page.locator(f'#links button[data-id="{ANCHOR}"]')
                    if state == 'resolved':
                        link.click()
                        row = page.locator(f'#rtl [data-source-line="{line + 3}"]')
                        expect(row.locator('mark')).to_have_text(TEXT)
                    else:
                        # A stale reviewed trace must never expose a jump to the old range.
                        expect(link).to_have_count(0)
                        expect(page.locator('#links')).not_to_be_empty()
                    print('PASS:', state)
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
