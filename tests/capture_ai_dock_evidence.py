"""Capture the AI dock with a fixed local fixture in both themes."""
from browser_pattern_sections import fixture_server, sync_playwright
from browser_ai_dock_layout import EMIT
import sys


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.goto(url)
            page.wait_for_function("() => document.querySelector('#jump')?.value")
            page.locator('#ai-dock-toggle').click()
            page.locator('#ai-review-dock [data-ai-right]').click()
            page.wait_for_function("() => document.querySelector('#ai-review-dock').dataset.placement === 'right'")
            if '--questions' in sys.argv:
                page.evaluate("""() => window.dispatchEvent(new CustomEvent('sael:ai-questions', {detail:{items:[{
                  questionId:'QA-FIXTURE', version:2, state:'awaiting_reevaluation',
                  requirementId:document.querySelector('#jump').value, snapshotId:'fixture', profileId:'default',
                  question:'同時 Read/Write の期待は？', designerAnswer:{author:'fixture',text:'仕様を再確認',version:2}
                }]}}))""")
                page.get_by_text('QA-FIXTURE', exact=False).wait_for()
                page.screenshot(path='docs/ui-evidence/ai-questions-dark.png')
                page.locator('details').filter(has=page.locator('#theme')).first.locator('summary').click()
                page.locator('#theme').click()
                page.screenshot(path='docs/ui-evidence/ai-questions-light.png')
                return
            page.evaluate(EMIT)
            page.locator('[data-freshness="stale"]').wait_for()
            page.screenshot(path='docs/ui-evidence/ai-dock-dark.png')
            page.locator('details').filter(has=page.locator('#theme')).first.locator('summary').click()
            page.locator('#theme').click()
            page.screenshot(path='docs/ui-evidence/ai-dock-light.png')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
