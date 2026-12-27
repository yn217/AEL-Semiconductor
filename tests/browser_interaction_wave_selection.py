"""Check selection synchronization between candidate waves and the phase table."""
from pathlib import Path
from threading import Thread
import os
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1920, "height": 1080})
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    # Exercise the production static allowlist and module graph.
                    assert page.evaluate("async () => typeof (await import('/features/waveform/waveform.js')).setupWaveform") == 'function'
                    page.locator('details:has(#interaction-preview-open) > summary').click()
                    page.locator('#interaction-preview-open').click()
                    dialog = page.get_by_role('dialog', name='動作組合せ候補')
                    dialog.locator('[data-left=READ][data-right=WRITE]').click(timeout=20000)
                    dialog.locator('[data-cases] button').first.click()
                    wave = dialog.locator('.timing-waves [data-expectation]').first
                    expect(wave).to_be_attached()
                    expect(dialog.locator('.timing-waves [data-expectation][tabindex="0"]')).to_have_count(1)
                    expect(dialog.locator('.timing-grid [data-expectation][tabindex="0"]')).to_have_count(1)
                    row = wave.get_attribute('data-row')
                    same_lane = dialog.locator('.timing-waves [data-row="' + row + '"][data-expectation]')
                    if same_lane.count() > 1:
                        wave.focus()
                        page.keyboard.press('ArrowRight')
                        expect(same_lane.nth(1)).to_be_focused()
                    key = wave.get_attribute('data-expectation')
                    wave.press('Enter')
                    cell = dialog.locator('.timing-grid [data-expectation="' + key + '"]')
                    expect(wave).to_have_attribute('aria-pressed', 'true')
                    expect(cell).to_have_attribute('aria-pressed', 'true')
                    expect(dialog.locator('[data-detail]')).to_contain_text('観測点')
                    expect(dialog.locator('[data-detail]')).to_contain_text('clock domain')
                    # Select a different expectation if this case has one.
                    for candidate in dialog.locator('.timing-grid [data-expectation]').all():
                        if candidate.get_attribute('data-expectation') != key:
                            candidate.click()
                            expect(wave).to_have_attribute('aria-pressed', 'false')
                            break
                    output = os.environ.get('SAEL_UI_EVIDENCE')
                    if output:
                        folder = Path(output)
                        folder.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(folder / 'dark.png'))
                        page.locator('#theme').evaluate('e => e.click()')
                        page.screenshot(path=str(folder / 'light.png'))
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()
    print('Interaction wave selection: PASS')


if __name__ == '__main__':
    main()
