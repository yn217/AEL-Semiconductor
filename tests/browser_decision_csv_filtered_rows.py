"""DT-AT-08: compare a filtered, multi-page table with its CSV download."""
import csv
import json
import os
import platform
import subprocess
from hashlib import sha256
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
    with TemporaryDirectory() as tmp:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'fifo',
                                  ignore=shutil.ignore_patterns('.sael-cache'))
        fixture = project / 'analysis/decision-table-preview.json'
        table = json.loads(fixture.read_text(encoding='utf8'))
        table['axes'].append(dict(id='scenario', partitions=[dict(id=f's{i}') for i in range(21)]))
        fixture.write_text(json.dumps(table, ensure_ascii=False), encoding='utf8')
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
                        page = browser.new_page(accept_downloads=True)
                        # Exercise the browser download path without a native save dialog.
                        page.add_init_script("Object.defineProperty(window,'showSaveFilePicker',{value:undefined})")
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details:has(#decision-preview-open) > summary').click()
                        page.locator('#decision-preview-open').click()
                        dialog = page.get_by_role('dialog', name='決定表の候補評価')
                        rows = dialog.locator('tbody tr[data-case-id]')
                        expect(rows.first).to_be_visible(timeout=30000)
                        dialog.locator('[data-axis]').select_option('rst')
                        dialog.locator('[data-value]').fill('1')
                        dialog.locator('[data-add]').click()
                        expect(rows.first.locator('td').nth(2)).to_have_text('1')
                        dialog.locator('[data-gaps-only]').check()
                        expect(rows.first).to_be_visible()
                        seen, pages = {}, 0
                        while True:
                            pages += 1
                            for row in rows.all():
                                identity = row.get_attribute('data-case-id')
                                assert identity not in seen
                                axes = row.locator('td').all_text_contents()[2:2+len(table['axes'])]
                                outputs = {}
                                for button in row.locator('button[data-output-id]').all():
                                    label = button.inner_text().split(' · ', 1)[1]
                                    label = label.removeprefix('式 [expression]: ')
                                    outputs[button.get_attribute('data-output-id')] = (
                                        button.get_attribute('data-specification-state'), label)
                                seen[identity] = (axes, outputs)
                            following = dialog.locator('[data-next]')
                            if following.is_disabled():
                                break
                            old = rows.first.get_attribute('data-case-id')
                            following.click()
                            expect(rows.first).not_to_have_attribute('data-case-id', old)
                        with page.expect_download() as download:
                            dialog.locator('[data-export-csv]').click()
                        path = Path(tmp) / 'result.csv'
                        download.value.save_as(path)
                        with path.open(encoding='utf-8-sig', newline='') as stream:
                            exported = list(csv.DictReader(stream))
                        assert pages >= 2 and len(exported) == len(seen) == 252, (pages, len(exported), len(seen))
                        assert download.value.suggested_filename == 'decision-preview.csv'
                        expect(dialog.locator('[role=status]').first).to_contain_text('CSV を出力しました')
                        if destination := os.environ.get('SAEL_UI_EVIDENCE'):
                            out = Path(destination)
                            out.mkdir(parents=True, exist_ok=True)
                            for theme in ('dark', 'light'):
                                page.evaluate("theme => document.body.classList.toggle('light', theme === 'light')", theme)
                                page.screenshot(path=str(out / f'decision-csv-{theme}.png'))
                        for row in exported:
                            axes, outputs = seen.pop(row['caseId'])
                            assert axes == [row[a['id']] for a in table['axes']]
                            assert row['rst'] == '1'
                            assert outputs == {out: (row[out + ':state'], row[out + ':expectation']) for out in outputs}
                        assert not seen
                        evidence = dict(browser=f'msedge {browser.version}', fixture='sync_fifo + 21 scenarios',
                                        baseCommit=subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True,
                                                              text=True, check=True).stdout.strip(),
                                        viewerSha256=sha256((ROOT / 'viewer/features/decision-table/decision-preview.mjs').read_bytes()).hexdigest(),
                                        platform=platform.platform(), python=platform.python_version(), issue=110,
                                        filter={'rst': '1', 'gaps': True}, pages=pages, rows=len(exported),
                                        result='pass', independentReview='pending')
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
    (ROOT / 'evidence/browser/decision-filtered-csv.json').write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
