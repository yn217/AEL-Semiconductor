"""Check decision-cell evidence navigation and retained context."""
import os
import re
import json
import platform
import subprocess
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url, wait_until='domcontentloaded', timeout=120000)
            try:
                page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached', timeout=90000)
            except Exception as error:
                raise AssertionError(f'Workbench did not initialize: {errors}; {page.locator("#status").inner_text()}') from error
            for mode in ('snapshot', 'profile'):
                page.evaluate("mode => {const q=new URLSearchParams(location.hash.slice(1));"
                              "const context={snapshotId:mode==='snapshot'?'stale':q.get('rev'),"
                              "profileId:mode==='profile'?'other':q.get('profile')};"
                              "window.dispatchEvent(new CustomEvent('sael:source-jump',"
                              "{detail:{sourceContext:context}}))}", mode)
                expect(page.locator('#notice')).to_contain_text('再読込')
            menu = page.locator("details:has(#decision-preview-open) > summary")
            menu.click()
            page.locator("#decision-preview-open").click()
            dialog = page.get_by_role("dialog", name="決定表の候補評価")
            cell = dialog.locator("tbody td button").first
            expect(cell).to_be_visible(timeout=30000)
            case_id = cell.locator("xpath=ancestor::tr").get_attribute("data-case-id")
            cell.click()
            source = dialog.locator("[data-detail]").get_by_role("button", name="原文へ").first
            expect(source).to_be_enabled()
            source.click()
            expect(dialog).to_be_hidden()
            expect(page.locator('#selection-context')).to_contain_text(case_id)
            if os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(os.environ['SAEL_UI_EVIDENCE'])
                directory.mkdir(parents=True, exist_ok=True)
                for theme in ('dark', 'light'):
                    page.evaluate("(theme) => document.body.classList.toggle('light', theme === 'light')", theme)
                    page.screenshot(path=str(directory / ('condition-source-' + theme + '.png')))
            if not page.locator("#decision-preview-open").is_visible():
                menu.click()
            page.locator("#decision-preview-open").click()
            expect(dialog).to_be_visible()
            expect(dialog.locator(f'tr[data-case-id="{case_id}"]')).to_be_attached(timeout=30000)
            expect(dialog.locator("[data-detail]")).not_to_be_empty()
            row_id = dialog.locator(f'tr[data-case-id="{case_id}"] td').first
            row_id.click()
            row_source = dialog.locator("[data-detail]").get_by_role("button", name="原文へ").first
            expect(row_source).to_be_enabled()
            row_source.click()
            expect(dialog).to_be_hidden()
            if not page.locator("#decision-preview-open").is_visible():
                menu.click()
            page.locator("#decision-preview-open").click()
            expect(dialog).to_be_visible()
            expect(dialog.locator(f'tr[data-case-id="{case_id}"]')).to_be_attached(timeout=30000)
            # An explicit related RTL trace must navigate to the same project
            # and preserve the selected output on return.
            outputs = dialog.locator('button[data-output-id]')
            rtl = dialog.locator('[data-detail]').get_by_role('button', name=re.compile(r' · rtl · '))
            chosen = None
            for i in range(min(outputs.count(), 20)):
                outputs.nth(i).click()
                if rtl.count():
                    chosen = outputs.nth(i).locator('xpath=ancestor::tr').get_attribute('data-case-id')
                    output = outputs.nth(i).get_attribute('data-output-id')
                    break
            assert chosen, 'No explicit RTL evidence in the first page'
            rtl.first.click()
            expect(dialog).to_be_hidden()
            expect(page.locator('#right-kind')).to_have_value('rtl', timeout=30000)
            if not page.locator('#decision-preview-open').is_visible():
                menu.click()
            page.locator('#decision-preview-open').click()
            expect(dialog.locator(f'tr[data-case-id="{chosen}"] td[aria-selected="true"] '
                                  f'button[data-output-id="{output}"]')).to_be_attached(timeout=30000)
            dialog.get_by_role('button', name='この出力の規則・根拠を比較').click()
            comparison = page.get_by_role('dialog', name='適用規則の比較')
            rule_source = comparison.get_by_role('button', name='原文へ').first
            expect(rule_source).to_be_enabled(timeout=30000)
            rule_source.click()
            expect(comparison).to_be_hidden()
            expect(dialog).to_be_hidden()
            expect(page.locator('#selection-context')).to_contain_text(chosen)
            if not page.locator('#decision-preview-open').is_visible():
                menu.click()
            page.locator('#decision-preview-open').click()
            expect(dialog.locator(f'tr[data-case-id="{chosen}"] td[aria-selected="true"] '
                                  f'button[data-output-id="{output}"]')).to_be_attached(timeout=30000)
            if destination := os.environ.get('SAEL_DECISION_NAV_EVIDENCE'):
                root = Path(__file__).resolve().parents[1]
                commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True,
                                        text=True, check=True).stdout.strip()
                record = dict(issue=109, commit=commit, platform=platform.platform(),
                    python=platform.python_version(), browser='msedge ' + browser.version,
                    fixture='examples/sync_fifo', caseId=chosen, outputId=output,
                    checks=['snapshot and profile mismatch rejected', 'spec source and return',
                            'explicit RTL source and selected cell restored',
                            'rule comparison source and selected cell restored'],
                    patternCheck='python tests/browser_decision_pattern_link.py', result='pass',
                    independentReview='pending')
                Path(destination).write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
        finally:
            browser.close()


if __name__ == "__main__":
    main()
