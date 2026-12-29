"""Verify explicit save-and-next against an isolated project copy."""
from pathlib import Path
from shutil import copytree, ignore_patterns
from tempfile import TemporaryDirectory
import os
from browser_compare_scroll import local_server, sync_playwright


def main():
    with TemporaryDirectory() as temp:
        project = Path(temp) / 'fifo'
        copytree(Path(__file__).resolve().parents[1] / 'examples/sync_fifo', project,
                 ignore=ignore_patterns('*.sqlite3*', '.sael-cache', '__pycache__'))
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page()
                page.goto(url)
                page.locator('#spec .raw').first.wait_for()
                page.locator('#workflow-navigator-open').click()
                nav = page.get_by_role('dialog', name='作業ナビゲーション')
                nav.locator('[data-workflow]').select_option('WF03')
                nav.locator('[data-scenario]').select_option('3')
                nav.locator('[data-activate]').click()
                page.get_by_role('dialog', name='決定表の候補評価').locator('[data-close]').click()
                task = page.locator('#active-task-context')
                task.locator('[data-save-next]:enabled').wait_for()
                task.locator('[data-state]').select_option('BLOCKED')
                task.locator('[data-note]').fill('参照未確認')
                if os.environ.get('SAEL_UI_EVIDENCE_DIR'):
                    dest = Path(os.environ['SAEL_UI_EVIDENCE_DIR'])
                    dest.mkdir(parents=True, exist_ok=True)
                    task.locator('[data-save-next]').scroll_into_view_if_needed()
                    page.screenshot(path=str(dest / 'save-next-dark.png'))
                    page.locator('#theme').evaluate('button => button.click()')
                    page.screenshot(path=str(dest / 'save-next-light.png'))
                task.locator('[data-save-next]').click(timeout=10000)
                task.locator('strong').first.filter(has_text='SC-04').wait_for(timeout=15000)
            finally:
                browser.close()


if __name__ == '__main__':
    main()
