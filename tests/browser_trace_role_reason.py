"""PRD-006: selected graph edges display their recorded role and rationale."""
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
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(folder) / 'fifo',
                                 ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.locator('#jump option[value="REQ-FIFO-003"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-003')
                page.locator('[data-trace-graph-toggle]').click()
                graph = page.locator('#trace-graph')
                graph.locator('[data-node-id="REQ-FIFO-003"]').click()
                graph.locator('[data-graph-expand]').click()
                edge = graph.locator('[data-edge-id]').first
                edge.wait_for()
                trace = json.loads((project / '.sael/traces' / (edge.get_attribute('data-edge-id') + '.json')).read_text('utf8'))
                edge.click()
                detail = graph.locator('[data-graph-detail]')
                expect(detail).to_contain_text('役割 · ' + (trace.get('role') or '未判定'))
                expect(detail).to_contain_text('関連付け理由 · ' + (trace.get('rationale', '').strip() or '未登録'))
                evidence = ROOT / 'evidence/browser/trace-role-reason'
                evidence.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(evidence / 'dark.png'))
                page.locator('#theme').evaluate('(button) => button.click()')
                page.screenshot(path=str(evidence / 'light.png'))
            finally:
                browser.close()
                server.shutdown()


if __name__ == '__main__':
    main()
