"""Exercise CDC crossing review and local exports in the browser."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src'), str(ROOT / 'tests/unit')]
from playwright.sync_api import sync_playwright
from browser_compare_scroll import local_server
from test_sta_cdc_text import setup
from test_cdc_rule_review import RAW


def main():
    with TemporaryDirectory() as tmp:
        project, model, template = setup(tmp, RAW)
        req = next(r for r in model.by_kind['Requirement'] if r['verificationScope'] == 'leaf'
                   and model.profile in r['applicability']['profiles'])
        with local_server(project) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1000}, accept_downloads=True)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(url, wait_until='domcontentloaded', timeout=120000)
                page.locator('summary').filter(has_text='検証資料').click()
                page.get_by_role('button', name='EDA 制約').click()
                dialog = page.locator('.eda-dialog[open]')
                dialog.get_by_text('STA / CDC 原報告プレビュー').click()
                dialog.locator('[data-sta-file]').select_option('ART-CDC')
                dialog.locator('[data-sta-format]').select_option('cdc-rule-subset')
                for field, value in [('tool', 'cdc-tool'), ('version', '2.1'), ('digest', 'a'*64), ('mode', 'functional')]:
                    dialog.locator('[data-sta-'+field+']').fill(value)
                dialog.locator('[data-sta-open]').click()
                card = dialog.locator('[data-sta-rows] article').first
                card.get_by_text('engineer', exact=False).wait_for()
                card.get_by_role('checkbox').check()
                card.get_by_label('要求 ID').fill(req['id'])
                dialog.locator('[data-template-file]').set_input_files(str(template))
                dialog.locator('[data-candidate]').click()
                dialog.locator('[data-export]').wait_for(timeout=30000)
                with page.expect_download() as download:
                    dialog.locator('[data-export]').click()
                run = json.loads(Path(download.value.path()).read_text('utf8'))
                assert run['lifecycle'] == 'draft'
                assert run['edaDiagnostics'][0]['resultKind'] == 'unknown'
                with page.expect_download() as download:
                    dialog.locator('[data-summary]').click()
                summary = json.loads(Path(download.value.path()).read_text('utf8'))
                assert summary['mappings'][0]['waiver']['state'] == 'reported'
                assert summary['approval'] is False and summary['executionVerified'] is False
                output = ROOT / 'evidence/browser/cdc-rule-review'
                output.mkdir(parents=True, exist_ok=True)
                for theme in ('dark', 'light'):
                    page.evaluate('(light) => document.body.classList.toggle("light", light)', theme == 'light')
                    dialog.evaluate('element => element.scrollTop = element.scrollHeight')
                    page.screenshot(path=str(output / (theme + '.png')))
                assert not errors, errors
            finally:
                browser.close()
    print('CDC crossing review and export: PASS')


if __name__ == '__main__':
    main()
