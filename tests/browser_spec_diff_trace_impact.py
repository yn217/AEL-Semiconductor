"""Check changed specification sections link to current traces in the Workbench."""
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    output = ROOT / 'evidence/browser/spec-diff-trace-impact'
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project, ignore=shutil.ignore_patterns('.sael-cache', '.git'))
        def git(*args):
            subprocess.run(['git', '-C', str(project), *args], check=True, capture_output=True)
        git('init')
        git('add', '-f', 'specs/fifo.md', '.sael/traces/TR-ALLOC-FIFO-003.json')
        git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-m', 'base')
        spec = project / 'specs/fifo.md'
        text = spec.read_text(encoding='utf-8')
        old = '同一edgeでreadが受理される場合'
        assert old in text
        spec.write_text(text.replace(old, '同一edgeでreadが受理された場合', 1), encoding='utf-8')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                for light in (False, True):
                    page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    if light:
                        page.locator('details:has(#theme) > summary').click()
                        page.locator('#theme').click()
                    page.locator('details:has(#diff-open) > summary').click()
                    page.locator('#diff-open').click()
                    dialog = page.locator('#source-diff-dialog')
                    dialog.locator('[data-file]').select_option('ART-SPEC')
                    dialog.locator('[data-sections]').click()
                    link = dialog.get_by_role('button', name='TR-ALLOC-FIFO-003', exact=False)
                    expect(link).to_be_visible(timeout=30000)
                    expect(dialog.locator('[data-rows]')).to_contain_text('内容の再確認候補')
                    page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                    link.click()
                    expect(dialog.locator('[data-status]')).to_contain_text('TR-ALLOC-FIFO-003', timeout=30000)
                    expect(dialog.locator('[data-rows]')).to_contain_text('REQ-FIFO-003 → CMP-FIFO')
                    page.close()
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
