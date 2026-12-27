"""Exercise independent state filters, keyboard controls and both export formats."""
import csv
import io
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


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        path = project / 'analysis/interaction-preview.json'
        table = json.loads(path.read_text(encoding='utf8'))
        table['cases'][0]['expectations'][0]['value'] = ''
        path.write_text(json.dumps(table, ensure_ascii=False), encoding='utf8')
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
                        page = browser.new_page()
                        page.add_init_script("""window.exports=[];
                          window.showSaveFilePicker=async()=>({createWritable:async()=>{
                            const record={chunks:[],closed:false};window.exports.push(record);
                            return {write:async c=>record.chunks.push(c),close:async()=>record.closed=true,
                              abort:async()=>record.aborted=true}}})""")
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details:has(#interaction-preview-open) > summary').click()
                        page.locator('#interaction-preview-open').click()
                        dialog = page.get_by_role('dialog', name='動作組合せ候補')
                        pair = dialog.locator('[data-left=READ][data-right=WRITE]')
                        expect(pair).to_be_visible(timeout=30000)
                        original_count = int(pair.inner_text())
                        gaps = dialog.locator('[data-gaps]')
                        gaps.focus()
                        gaps.press('Space')
                        expect(gaps).to_be_checked()
                        expect(pair).to_have_text('1')
                        execution = dialog.locator('[data-execution]')
                        execution.focus()
                        execution.press('Home')
                        execution.press('ArrowDown')
                        execution.press('ArrowDown')
                        expect(execution).to_have_value('not_run')
                        expect(pair).to_have_text('1')
                        pair.click()
                        expect(dialog.locator('[data-cases]')).to_contain_text('OPC-FIFO-01')
                        dialog.locator('[data-export-json]').click()
                        page.wait_for_function('() => window.exports[0]?.closed')
                        dialog.locator('[data-export-csv]').click()
                        page.wait_for_function('() => window.exports[1]?.closed')
                        files = page.evaluate("window.exports.map(f=>({closed:f.closed,text:f.chunks.join('')}))")
                        assert all(f['closed'] for f in files)
                        js = json.loads(files[0]['text'])
                        csv_rows = list(csv.DictReader(io.StringIO(files[1]['text'])))
                        assert js['gapsOnly'] and not js['verified'] and js['count'] == len(csv_rows) == 1
                        assert js['cases'][0]['id'] == csv_rows[0]['case_id'] == 'OPC-FIFO-01'
                        assert js['cases'][0]['status']['execution'] == csv_rows[0]['execution_state'] == 'not_run'
                        assert js['cases'][0]['status']['specification'] == csv_rows[0]['specification_state'] == 'gap'
                        execution.select_option('stale')
                        expect(pair).to_be_disabled()
                        execution.select_option('fail')
                        expect(pair).to_be_disabled()
                        gaps.focus()
                        gaps.press('Space')
                        expect(gaps).not_to_be_checked()
                        execution.select_option('not_run')
                        expect(pair).to_have_text(str(original_count))
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
    print('PASS: filtered matrix, keyboard, CSV and JSON keep specification and execution separate')


if __name__ == '__main__':
    main()
