"""Check project dialog request lifecycle in the actual Workbench."""
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from sael.project.project_sessions import ProjectSessions
OUTPUT = ROOT / 'evidence/browser/project-settings'


def main():
    with local_server(ROOT / 'examples/sync_fifo') as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
            held, opens = [], []
            sessions = ProjectSessions(ROOT / 'examples/sync_fifo', [], None)
            catalog = {'data': {'projects': sessions.catalog(), 'currentProjectId': '0'}}

            def intercept(route):
                action = route.request.post_data_json.get('action')
                if action == 'open':
                    opens.append(route)
                elif action == 'list' and not held:
                    held.append(route)
                elif action == 'list':
                    route.fulfill(json=catalog)
                else:
                    route.continue_()

            page.route('**/api/v1/projects', intercept)

            def open_dialog():
                menu = page.locator('details:has(#project-open)')
                if not menu.evaluate('el => el.open'):
                    menu.locator('summary').click()
                page.locator('#project-open').click()

            open_dialog()
            page.wait_for_function('document.querySelector("[data-project-status]").textContent.includes("登録")')
            assert held, 'First project request was not intercepted'
            dialog = page.get_by_role('dialog', name='プロジェクトと表示設定')
            dialog.locator('[data-close]').click()
            open_dialog()
            options = dialog.locator('[data-projects] option')
            expect(options).to_have_count(2)
            held[0].fulfill(json=catalog)
            page.wait_for_timeout(300)
            expect(options).to_have_count(2)
            dialog.locator('[data-projects]').select_option(index=1)
            expect(dialog.locator('[data-open-project]')).to_be_enabled()
            OUTPUT.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(OUTPUT / 'project-settings-dark.png'))
            menu = page.locator('details:has(#theme)')
            # Theme controls are outside the modal, so close it before switching.
            dialog.locator('[data-close]').click()
            if not menu.evaluate('el => el.open'):
                menu.locator('summary').click()
            page.locator('#theme').click()
            if menu.evaluate('el => el.open'):
                menu.locator('summary').click()
            open_dialog()
            expect(options).to_have_count(2)
            dialog.locator('[data-projects]').select_option(index=1)
            page.screenshot(path=str(OUTPUT / 'project-settings-light.png'))
            dialog.locator('[data-open-project]').click()
            expect(dialog.locator('[data-project-status]')).to_contain_text('準備中')
            assert opens, 'Open request was not intercepted'
            page.evaluate('window.projectDialogTestMarker = true')
            dialog.locator('[data-close]').click()
            opens[0].fulfill(json={'data': {'url': url}})
            page.wait_for_timeout(300)
            assert page.evaluate('window.projectDialogTestMarker === true'), 'Closed dialog redirected'
        finally:
            browser.close()


if __name__ == '__main__':
    main()
