"""Review and explicitly publish a draft candidate in an isolated project."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src'), str(ROOT / 'tests/unit')]
from playwright.sync_api import sync_playwright
from browser_compare_scroll import local_server
from test_sta_cdc_text import setup
from test_cdc_rule_review import RAW, body_for
from sael.integration.cdc_rule_review import candidate
import model_loader


def main():
    with TemporaryDirectory() as tmp:
        project, model, template = setup(tmp, RAW)
        req = next(r for r in model.by_kind['Requirement'] if r['verificationScope'] == 'leaf'
                   and model.profile in r['applicability']['profiles'])
        result = candidate(model, body_for(model, template, req))
        run_file, summary_file = Path(tmp) / 'candidate.json', Path(tmp) / 'summary.json'
        run_file.write_text(json.dumps(result['candidate']), encoding='utf8')
        summary_file.write_text(json.dumps(result['summary']), encoding='utf8')
        with local_server(project) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(url, wait_until='domcontentloaded', timeout=120000)
                page.locator('summary').filter(has_text='検証資料').click()
                page.get_by_role('button', name='EDA 制約').click()
                dialog = page.locator('.eda-dialog[open]')
                dialog.get_by_text('EDA 候補の照合・公開').click()
                dialog.locator('[data-import-run]').set_input_files(str(run_file))
                dialog.locator('[data-import-summary]').set_input_files(str(summary_file))
                dialog.locator('[data-import-review]').click()
                dialog.locator('[data-import-confirm]').wait_for(timeout=30000)
                assert dialog.locator('[data-import-publish]').is_disabled()
                assert not (project / '.sael/evidence').exists()
                dialog.locator('[data-import-reason]').fill('Crossing and waiver source reviewed')
                dialog.locator('[data-import-ack]').check()
                output = ROOT / 'evidence/browser/eda-candidate-import'
                output.mkdir(parents=True, exist_ok=True)
                for theme in ('dark', 'light'):
                    page.evaluate('(light) => document.body.classList.toggle("light", light)', theme == 'light')
                    page.screenshot(path=str(output / (theme + '.png')))
                dialog.locator('[data-import-publish]').click()
                dialog.locator('[data-import-reload]').wait_for(timeout=60000)
                assert 'draft を公開しました' in dialog.locator('[data-import-status]').inner_text()
                loaded = model_loader.load(project)
                published = loaded.records[result['candidate']['id']]
                assert published['lifecycle'] == 'draft'
                assert published['extensions']['edaCandidateReview']['approval'] is False
                assert not errors, errors
            finally:
                browser.close()
    print('EDA candidate review and explicit draft publication: PASS')


if __name__ == '__main__':
    main()
