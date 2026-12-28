"""Verify explicit STA candidate review and local JSON export in the browser."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src'), str(ROOT / 'tests/unit')]
from playwright.sync_api import sync_playwright
from browser_compare_scroll import local_server
from test_sta_cdc_text import setup


def main():
    raw = ('Startpoint: top/a\nEndpoint: top/b\nPath Group: clk\nCheck Type: setup\n'
           'Launch Clock: clk_a\nCapture Clock: clk_b\nslack (VIOLATED) -120\n')
    with TemporaryDirectory() as tmp:
        project, model, template = setup(tmp, raw)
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
                for field, value in [('tool', 'cdc-tool'), ('version', '2.1'), ('digest', 'a'*64),
                                     ('mode', 'functional'), ('corner', 'slow')]:
                    dialog.locator('[data-sta-'+field+']').fill(value)
                dialog.locator('[data-sta-unit]').select_option('ps')
                dialog.locator('[data-sta-open]').click()
                card = dialog.locator('[data-sta-rows] article').first
                card.get_by_role('checkbox').check()
                card.get_by_label('要求 ID').fill(req['id'])
                card.get_by_label('対象範囲').fill('top')
                card.get_by_label('Domain').fill('clk_a')
                dialog.locator('[data-template-file]').set_input_files(str(template))
                dialog.locator('[data-candidate]').click()
                dialog.locator('[data-export]').wait_for(timeout=30000)
                assert '未保存・未承認' in dialog.locator('[data-candidate-status]').inner_text()
                with page.expect_download() as download:
                    dialog.locator('[data-export]').click()
                candidate = json.loads(Path(download.value.path()).read_text('utf8'))
                assert candidate['lifecycle'] == 'draft'
                assert candidate['edaMeasurements'][0]['value'] == -0.12
                with page.expect_download() as download:
                    dialog.locator('[data-summary]').click()
                summary = json.loads(Path(download.value.path()).read_text('utf8'))
                assert summary['approval'] is False and summary['executionVerified'] is False
                output = ROOT / 'evidence/browser/sta-slack-review'
                output.mkdir(parents=True, exist_ok=True)
                for theme in ('dark', 'light'):
                    page.evaluate('(light) => document.body.classList.toggle("light", light)', theme == 'light')
                    dialog.evaluate('element => element.scrollTop = element.scrollHeight')
                    page.screenshot(path=str(output / (theme + '.png')))
                assert not errors, errors
            finally:
                browser.close()
    print('STA candidate review and export: PASS')


if __name__ == '__main__':
    main()
