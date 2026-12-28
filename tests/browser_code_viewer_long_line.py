"""Exercise bounded code-viewer previews and column navigation on generated RTL."""
from hashlib import sha256
from pathlib import Path
from shutil import copytree, ignore_patterns
from tempfile import TemporaryDirectory
from threading import Thread
import json
import os
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        copytree(serve.PROJECT, project, ignore=ignore_patterns('.sael-cache', '.sael-workbench'))
        rtl = project / 'rtl/sync_fifo.sv'
        original = rtl.read_bytes()
        content = original + b'\n' + ('//' + '信号🙂' * 12000 + ' END-LONG-LINE\n').encode()
        rtl.write_bytes(content)
        artifact = project / '.sael/artifacts/ART-RTL.json'
        record = json.loads(artifact.read_text(encoding='utf8'))
        record['contentHash'] = sha256(content).hexdigest()
        artifact.write_text(json.dumps(record, ensure_ascii=False), encoding='utf8')
        for path in (project / '.sael/anchors').glob('*.json'):
            anchor = json.loads(path.read_text(encoding='utf8'))
            if anchor.get('artifact') == 'ART-RTL':
                anchor['snapshot']['contentHash'] = record['contentHash']
                path.write_text(json.dumps(anchor, ensure_ascii=False), encoding='utf8')
        template = json.loads((project / '.sael/anchors/ANC-RTL-RD-DATA.json').read_text(encoding='utf8'))
        for i in range(300):
            anchor = dict(template, id=f'ANC-DENSE-{i:04d}')
            (project / f'.sael/anchors/{anchor["id"]}.json').write_text(json.dumps(anchor, ensure_ascii=False), encoding='utf8')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    page = browser.new_page(viewport={'width': 1440, 'height': 900})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
                    page.on('response', lambda response: errors.append(f'{response.status} {response.url}') if response.status >= 400 else None)
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.locator('details:has(button:text-is("Code Viewer")) > summary').click()
                    page.get_by_role('button', name='Code Viewer', exact=True).click()
                    dialog = page.locator('#code-viewer')
                    dialog.locator('[data-cv-file]').select_option('ART-RTL')
                    dialog.locator('[data-anchor-page-next]').click()
                    expect(dialog.locator('[data-anchor-page-label]')).to_contain_text('2')
                    dialog.locator('[data-anchor-page-prev]').click()
                    expect(dialog.locator('[data-anchor-page-label]')).to_contain_text('1')
                    dialog.locator('[data-line="50"] [data-gutter]').click()
                    popup = dialog.locator('[data-cv-popup]')
                    popup.get_by_role('button', name='次の候補').click()
                    popup.get_by_role('button', name='ANC-DENSE-0299', exact=False).click()
                    expect(dialog.locator('[data-cv-location]')).to_have_attribute('data-line', '50')
                    line = len(content.decode().splitlines())
                    dialog.locator(f'[data-column-more="{line}"]').click()
                    panel = dialog.locator('[data-cv-columns]')
                    expect(panel).to_be_visible()
                    expect(panel.locator('pre')).to_contain_text('信号')
                    panel.locator('[data-col-next]').click()
                    expect(panel.locator('input')).to_have_value('4097')
                    panel.locator('[data-col-close]').click()
                    dialog.locator('[data-cv-search] input').fill('END-LONG-LINE')
                    dialog.locator('[data-cv-search] button').first.click()
                    result = dialog.locator('[data-cv-results] button').first
                    try:
                        result.wait_for(state='visible', timeout=8000)
                    except Exception as error:
                        raise AssertionError(ascii(dialog.locator('[data-cv-results]').inner_text()[:200])) from error
                    result.click()
                    expect(panel.locator('pre mark')).to_have_text('END-LONG-LINE')
                    if output := os.environ.get('SAEL_UI_EVIDENCE'):
                        directory = Path(output)
                        directory.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(directory / 'dark.png'))
                        # Theme is outside the modal; use the same theme class as the viewer.
                        page.locator('body').evaluate("body => body.classList.add('light')")
                        page.screenshot(path=str(directory / 'light.png'))
                    browser.close()
            finally:
                server.shutdown()
                thread.join()
    print('Code viewer: bounded Unicode column navigation')


if __name__ == '__main__':
    main()
