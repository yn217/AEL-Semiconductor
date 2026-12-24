"""Exercise the offline math preview on a disposable specification."""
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
        with (project / 'specs/fifo.md').open('a', encoding='utf8') as stream:
            stream.write('\n\n数式 $\\frac{x_i^2}{\\sqrt{\\alpha+1}}$\n\n$$\n\\frac{x_i^2}\n{\\sqrt{\\alpha+1}}\n$$\n')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                line = page.locator('#spec .paging input')
                line.fill(str(len((project / 'specs/fifo.md').read_text(encoding='utf8').splitlines())))
                line.press('Enter')
                button = page.locator('#spec [data-math-source]').first
                try:
                    button.click(timeout=10000)
                except Exception:
                    print('page errors', errors, 'notice', page.locator('#notice').inner_text(),
                          'spec', page.locator('#spec').inner_text()[-600:])
                    raise
                assert page.locator('dialog.math-dialog math mfrac').count() == 1
                assert page.locator('dialog.math-dialog msubsup').count() == 1
                page.keyboard.press('Escape')
                page.locator('dialog.math-dialog').wait_for(state='detached')
                assert page.locator('dialog.math-dialog').count() == 0
                assert button.evaluate('e => e === document.activeElement')
                page.locator('#spec [data-math-block]').click()
                page.locator('dialog.math-dialog math mfrac').wait_for()
                assert page.locator('dialog.math-dialog msqrt').count() == 1
                page.keyboard.press('Escape')
                page.locator('dialog.math-dialog').wait_for(state='detached')
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
    print('Browser math preview: PASS')
