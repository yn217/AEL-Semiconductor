"""Verify bounded rendering and navigation within a large verification pattern."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


@contextmanager
def fixture_server(deferred=False, long_anchor=False):
    with TemporaryDirectory() as temp:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(temp) / 'fixture',
                                  ignore=shutil.ignore_patterns('.sael-cache'))
        path = project / '.sael/patterns/VP-FIFO-003-03.json'
        pattern = json.loads(path.read_text(encoding='utf8'))
        for section, prefix in [('preconditions', 'PRE'), ('stimulus', 'ST'), ('expected', 'CP')]:
            template = pattern[section][0]
            pattern[section].extend(dict(template, id=f'{prefix}-EXTRA-{i:03}') for i in range(45))
        path.write_text(json.dumps(pattern, ensure_ascii=False), encoding='utf8')
        anchor_dir = project / '.sael/anchors'
        template = json.loads((anchor_dir / 'ANC-SVA-A-FULL-REJECT.json').read_text(encoding='utf8'))
        if long_anchor:
            from source_index import Source, version
            from hashlib import sha256
            anchor_path = anchor_dir / 'ANC-SVA-A-FULL-REJECT.json'
            anchor = json.loads(anchor_path.read_text(encoding='utf8'))
            source_path = project / 'verif/fifo_sva.sv'
            source = Source(source_path, version(source_path.stat()))
            span = dict(startLine=17, startColumn=3, endLine=45, endColumn=10)
            anchor['snapshot']['span'] = span
            anchor['locator']['textHash'] = sha256(source.range_text(17, 3, 45, 10).encode()).hexdigest()
            anchor_path.write_text(json.dumps(anchor), encoding='utf8')
        trace_path = project / '.sael/traces/TR-CP-003-03-CP-01.json'
        trace = json.loads(trace_path.read_text(encoding='utf8'))
        for i in range(45):
            aid = f'ANC-SVA-EXTRA-{i:03}'
            (anchor_dir / (aid + '.json')).write_text(
                json.dumps(dict(template, id=aid, title=aid)), encoding='utf8')
            trace['anchors'].append(dict(anchorId=aid, role='check', order=i + 1))
        trace_path.write_text(json.dumps(trace, ensure_ascii=False), encoding='utf8')
        if deferred:
            for i in range(24):
                tid = f'TR-CP-EXTRA-{i:03}'
                (trace_path.parent / (tid + '.json')).write_text(
                    json.dumps(dict(trace, id=tid, title=tid), ensure_ascii=False), encoding='utf8')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f'http://127.0.0.1:{server.server_port}/'
            finally:
                server.shutdown()
                thread.join()


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 2560, 'height': 1440})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            page.locator('#right-kind').select_option('pattern')
            page.locator('#verification .pattern-index button[data-id="VP-FIFO-003-03"]').click()
            card = page.locator('#verification .pattern-card[data-id="VP-FIFO-003-03"]')
            card.wait_for(timeout=30000)
            assert card.locator('[data-checkpoint]').count() == 20
            for section in ('preconditions', 'stimulus', 'expected'):
                card.locator(f'[data-section="{section}"][data-section-page="20"]').click()
                assert card.locator(f'[data-section="{section}"]').count() == 2
            assert card.locator('[data-checkpoint="CP-EXTRA-019"]').count() == 1
            card.locator('[data-checkpoint="CP-EXTRA-019"]').click()
            assert card.locator('[data-checkpoint="CP-EXTRA-019"]').get_attribute('aria-pressed') == 'true'
            card.locator('[data-section="expected"][data-section-page="40"]').click()
            assert card.locator('[data-checkpoint="CP-EXTRA-044"]').count() == 1
            assert card.locator('[data-checkpoint]').count() <= 20
            page.locator('#compare-preset').select_option('spec-rtl')
            page.locator('details').filter(has=page.locator('#compare-pattern-toggle')).last.evaluate(
                'e => e.open = true')
            page.locator('#compare-pattern-toggle').click()
            compare = page.locator('#compare-patterns')
            compare.locator('select[aria-label="併記する検証パタン"]').select_option('VP-FIFO-003-03')
            previous = compare.locator('[data-section="expected"] button').first
            for _ in range(3):
                if previous.is_disabled():
                    break
                previous.click()
            compare.locator('[data-section="expected"] button').last.click()
            assert compare.locator('[data-compare-cp="CP-EXTRA-019"]').count() == 1
            compare.locator('[data-compare-cp="CP-EXTRA-019"]').click()
            assert compare.locator('[data-compare-cp="CP-EXTRA-019"]').get_attribute('aria-pressed') == 'true'
            compare.locator('[data-section="expected"] button').first.click()
            compare.locator('[data-compare-cp="CP-01"]').click()
            sva_nav = compare.locator('[data-section="compare-sva"]')
            sva_nav.get_by_role('button', name='次へ').click()
            sva_nav.get_by_role('button', name='次へ').click()
            sva_picker = compare.get_by_role('combobox', name='対応SVAの範囲')
            assert 0 < sva_picker.locator('option').count() <= 20
            assert sva_nav.get_by_role('button', name='次へ').is_disabled()
            sva_picker.select_option(index=1)
            sva_nav.get_by_role('button', name='前へ').click()
            sva_nav.get_by_role('button', name='次へ').click()
            assert sva_picker.input_value() == '1'
            if os.environ.get('SAEL_UI_EVIDENCE'):
                output = Path(os.environ['SAEL_UI_EVIDENCE'])
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(output / 'pattern-pages-dark.png'))
                page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open = true')
                page.locator('#theme').click()
                page.screenshot(path=str(output / 'pattern-pages-light.png'))
            page.locator('#right-kind').select_option('evidence')
            checkpoints = page.get_by_role('combobox', name='チェックポイント')
            checkpoints.wait_for()
            assert checkpoints.input_value() == 'CP-01'
            assert checkpoints.locator('option').count() <= 21
            navigation = page.locator('#verification label').filter(has=checkpoints).locator('+ .pattern-section-pages')
            navigation.get_by_role('button', name='次へ').click()
            navigation.get_by_role('button', name='次へ').click()
            checkpoints.select_option('CP-EXTRA-044')
            assert checkpoints.input_value() == 'CP-EXTRA-044'
        finally:
            browser.close()
    print('Pattern section paging: PASS')


if __name__ == '__main__':
    main()
