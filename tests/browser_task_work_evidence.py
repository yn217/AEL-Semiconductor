"""Headless CLI check of task evidence against an isolated FIFO project."""
import os
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=os.environ.get('CHROMIUM_EXECUTABLE'))
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-002')
            page.get_by_role('button', name='作業対象と根拠').click()
            dialog = page.locator('dialog[open][aria-label="作業対象と根拠"]')
            panel = dialog.locator('.task-work-evidence')
            panel.wait_for()
            assert 'REQ-FIFO-002' in panel.locator('[data-owner]').inner_text()
            page.wait_for_function("""() => {
              const text=document.querySelector('.task-work-evidence [data-excerpt]')?.textContent;
              return text && !text.includes('取得中');
            }""")
            assert '取得できません' not in panel.locator('[data-excerpt]').inner_text()
            for number in range(9, 19):
                panel.locator('[data-task]').select_option(f'GUI-{number:03}')
                assert panel.locator('[data-actions] button').count() == 3
            panel.locator('[data-task]').select_option('GUI-014')
            panel.locator('[data-pattern]').select_option('VP-FIFO-002-01')
            assert 'VP-FIFO-002-01' in panel.locator('[data-pattern-detail]').inner_text()
            page.wait_for_function("""() => document.querySelector('.task-work-evidence [data-inventory]')
              ?.textContent.includes('登録関連')""")
            checkpoints = panel.locator('[data-checkpoint] option')
            if checkpoints.count() > 1:
                panel.locator('[data-checkpoint]').select_option(index=1)
                assert '期待値' in panel.locator('[data-pattern-detail]').inner_text()
            panel.get_by_role('button', name='検証実装の根拠').click()
            sources = page.locator('dialog[open][aria-label="検証実装の根拠"]')
            sources.wait_for()
            assert sources.locator('[data-pattern]').input_value() == 'VP-FIFO-002-01'
            sources.locator('[data-close]').click()
            page.get_by_role('button', name='作業対象と根拠').click()
            panel.locator('[data-task]').select_option('GUI-012')
            panel.get_by_role('button', name='仕様とRTL').click()
            assert page.locator('#right-kind').input_value() == 'rtl'
            assert not errors, errors
            print('PASS: FIFO task navigation, source range, inventory, checkpoint and RTL handoff')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
