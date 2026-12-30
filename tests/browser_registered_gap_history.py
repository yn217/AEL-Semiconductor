"""Read the canonical gap audit history without modifying project sources."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from sael.combination.gap_journal import GapJournal
from gap_review import GapState
from sael.source.model_loader import digest


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            model = server.state.versions[0]
            record = dict(id='GAP-FORMAL', kind='GapRecord', revision=1, profileId=model.profile,
                          lifecycle='draft', gapKind='missing_expected', reason='Review example',
                          sourceAnchorRefs=[], targets=[], searchScope=dict(inspectedUnitRefs=['UNIT'],
                                                                           missingUnitRefs=[]))
            model.records[record['id']] = record
            model.by_kind['GapRecord'].append(record)
            second = dict(record, id='GAP-FORMAL-NEXT')
            model.records[second['id']] = second
            model.by_kind['GapRecord'].append(second)
            path = project / '.sael-workbench' / 'canonical-gap-actions.sqlite'
            path.parent.mkdir(exist_ok=True)
            journal = GapJournal(path)
            journal.initialize(GapState(record['id'], 1, digest(record), model.profile, ('target',), ('UNIT',)))
            action = dict(id='GA-TEST', gapRef=record['id'], gapRevision=1, gapDigest=digest(record),
                          profileId=model.profile, previousActionId=None, action='confirm',
                          reason='Source checked', actorId='reviewer', relatedRefs=[])
            journal.submit(action, verify_review=lambda *a, **k: True, references={},
                           snapshot_id=model.snapshot_id, rechecks={}, basis=dict(approvable=True))
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page()
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details:has(#interaction-preview-open) > summary').click()
                        page.locator('#interaction-preview-open').click()
                        dialog = page.get_by_role('dialog', name='動作組合せ候補')
                        dialog.locator('[data-gap-group=undefined]').click(timeout=30000)
                        dialog.get_by_role('button', name='missing_expected', exact=False).first.click()
                        dialog.get_by_text('正式承認の履歴').click()
                        expect(dialog.get_by_text('confirm · 適用 · reviewer')).to_be_visible()
                        expect(dialog.get_by_text('Source checked')).to_be_visible()
                        # Isolate UI navigation from approval persistence.
                        def mock_review(route):
                            if route.request.method == 'POST':
                                route.fulfill(json=dict(applied=True, state=dict(review='confirmed')))
                            else:
                                response = route.fetch()
                                data = response.json()
                                data['actions'] = [dict(id='GA-UI', action='confirm', reason='UI fixture')]
                                route.fulfill(response=response, json=data)
                        page.route('**/api/v1/gap-review*', mock_review)
                        pages = {}
                        def mock_pages(route):
                            from urllib.parse import parse_qs, urlparse
                            start = int(parse_qs(urlparse(route.request.url).query)['start'][0])
                            if start == 0:
                                response = route.fetch()
                                data = response.json()
                                pages['data'] = data
                                route.fulfill(response=response, json=dict(data, gaps=data['gaps'][:1], next=20))
                            else:
                                data = pages['data']
                                route.fulfill(json=dict(data, gaps=data['gaps'][1:], next=None))
                        page.route('**/api/v1/gaps?*', mock_pages)
                        dialog.locator('[data-gap-group=undefined]').click()
                        expect(dialog.locator('[data-gap-id]')).to_have_count(1)
                        dialog.get_by_role('button', name='missing_expected', exact=False).first.click()
                        dialog.get_by_text('正式承認の履歴').click()
                        dialog.get_by_placeholder('承認者 ID').fill('reviewer')
                        dialog.get_by_role('button', name='記録して次へ').click()
                        expect(dialog.locator('h3').filter(has_text='GAP-FORMAL-NEXT')).to_be_visible()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
