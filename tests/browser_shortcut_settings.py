"""#150: personal comparison shortcuts persist and invoke the shared commands."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

from browser_keyboard_traversal import project_server


def main(evidence=None):
    with project_server() as server, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        page.locator('#spec .raw').first.wait_for()
        page.get_by_text('移動キー設定', exact=True).click()
        settings = page.locator('.pane-shortcut-settings')
        search = settings.locator('label').filter(has_text='全体検索').locator('select')
        next_link = settings.locator('label').filter(has_text='次の関連').locator('select')
        previous = settings.locator('label').filter(has_text='前の関連').locator('select')
        search.select_option('Ctrl+Alt+G')
        next_link.select_option('F9')
        previous.select_option('F9')
        assert previous.input_value() == 'Shift+F8', 'Conflicting binding must be rejected'
        assert 'F9' in page.locator('#related-stepper small').inner_text()
        page.reload()
        page.locator('#spec .raw').first.wait_for()
        page.get_by_text('移動キー設定', exact=True).click()
        assert search.input_value() == 'Ctrl+Alt+G'
        assert next_link.input_value() == 'F9'
        if evidence:
            evidence.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(evidence / 'dark.png'))
            page.get_by_text('表示', exact=True).click()
            page.locator('#theme').click()
            if not settings.is_visible():
                page.get_by_text('移動キー設定', exact=True).click()
            page.screenshot(path=str(evidence / 'light.png'))
        page.keyboard.press('Control+Alt+G')
        page.locator('#quick-open[open]').wait_for()
        page.keyboard.press('Escape')
        assert not page.locator('#quick-open').is_visible()
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path)
    main(parser.parse_args().evidence)
