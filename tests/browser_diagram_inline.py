"""Check an explicitly expanded registered SVG in a disposable specification."""
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from playwright.sync_api import sync_playwright


def main():
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(folder) / 'fixture')
        spec = project / 'specs/fifo.md'
        with spec.open('a', encoding='utf8') as stream:
            stream.write('\n![FIFO functional view](fifo-diagram.svg)\n')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page()
                requests = []
                page.on('request', lambda request: requests.append(request.url))
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                field = page.locator('#spec .paging input')
                field.fill(str(len(spec.read_text(encoding='utf8').splitlines())))
                field.press('Enter')
                details = page.locator('#spec [data-diagram-preview]')
                details.wait_for()
                assert not any('/api/v1/diagram/' in url for url in requests)
                details.locator('summary').click()
                details.locator('svg').wait_for()
                assert details.locator('svg').count() == 1
                details.locator('summary').click()
                details.locator('svg').wait_for(state='detached')
                assert details.locator('svg').count() == 0
                details.locator('summary').click()
                details.locator('svg').wait_for()
                assert field.input_value() != ''
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
    print('Inline diagram preview: PASS')
