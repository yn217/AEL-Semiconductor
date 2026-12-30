"""DT-AT-08: gaps-only filter and 2-axis matrix operated from the keyboard."""
from pathlib import Path
import json
import platform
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
    with TemporaryDirectory() as folder:
        project = Path(folder) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    try:
                        page = browser.new_page()
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        page.locator("details:has(#decision-preview-open) > summary").click()
                        page.locator("#decision-preview-open").click()
                        dialog = page.get_by_role("dialog", name="決定表の候補評価")
                        expect(dialog.locator('tbody td button').first).to_be_visible(timeout=30000)
                        total_rows = dialog.locator('tbody tr').count()
                        gaps = dialog.locator('[data-gaps-only]')
                        gaps.focus()
                        page.keyboard.press('Space')
                        expect(gaps).to_be_checked()
                        expect(dialog.locator(':scope > p[role=status]')).to_contain_text('走査', timeout=30000)
                        for row in dialog.locator('tbody tr').all():
                            assert '記述あり' not in row.locator('td').nth(1).inner_text()
                        page.keyboard.press('Space')
                        expect(gaps).not_to_be_checked()
                        expect(dialog.locator('tbody tr')).to_have_count(total_rows, timeout=30000)
                        toggle = dialog.locator('[data-matrix-toggle]')
                        toggle.focus()
                        page.keyboard.press('Space')
                        expect(toggle).to_be_checked()
                        buttons = dialog.locator('tbody td button')
                        expect(buttons.first).to_be_visible(timeout=30000)
                        assert dialog.locator('thead th').count() >= 3
                        buttons.first.focus()
                        page.keyboard.press('Enter')
                        expect(dialog.locator('[data-detail]')).not_to_be_empty()
                        page.keyboard.press('Escape')
                        expect(dialog).to_be_visible()
                        expect(dialog.locator('[data-detail]')).to_be_empty()
                        expect(buttons.first).to_be_focused()
                        page.keyboard.press('Enter')
                        drill = dialog.get_by_role('button', name='構成条件を個別に表示')
                        drill.focus()
                        page.keyboard.press('Escape')
                        expect(dialog.locator('[data-detail]')).to_be_empty()
                        expect(buttons.first).to_be_focused()
                        first_cell = page.evaluate('document.activeElement.closest("td").cellIndex')
                        first_row = page.evaluate('document.activeElement.closest("tr").rowIndex')
                        for key in ('ArrowRight', 'ArrowDown'):
                            page.keyboard.press(key)
                        position = page.evaluate("""() => {
                          const cell=document.activeElement.closest('td');
                          return cell ? [cell.cellIndex,cell.closest('tr').rowIndex] : null
                        }""")
                        assert position is not None and position != [first_cell, first_row], position
                        page.keyboard.press('Enter')
                        expect(dialog.locator('[data-detail]')).not_to_be_empty()
                        dialog.get_by_role('button', name='構成条件を個別に表示').click()
                        expect(toggle).not_to_be_checked()
                        expect(dialog.get_by_role('button', name='集約マトリクスに戻る')).to_be_visible()
                        expect(dialog.locator('tbody td button').first).to_be_visible(timeout=30000)
                        dialog.get_by_role('button', name='集約マトリクスに戻る').click()
                        expect(toggle).to_be_checked()
                        expect(dialog.locator('tbody td button').first).to_be_visible(timeout=30000)
                        evidence = dict(issue=163, commit=subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout.strip(), fixture='examples/sync_fifo copy',
                            browser='msedge ' + browser.version, platform=platform.platform(), python=platform.python_version(),
                            checks=['gaps filter', '2-axis matrix', 'arrow keys', 'Enter', 'Escape', 'drilldown return'],
                            result='pass', independentReview='pending')
                        (ROOT / 'evidence/browser/decision-matrix-keyboard-current.json').write_text(
                            json.dumps(evidence, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
