"""Exercise the extraction comparison UI with isolated source and ledger responses."""
from pathlib import Path
import json
import sys
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            source = dict(documentId='DOC-FIFO', documentRevisionId='REV-1', occurrenceId='O-1',
                          occurrenceDigest='HASH', text='Fullでない場合、Write要求を受理する。', nextOffset=1500)
            group = dict(id='G-1', obligation='O-1', differences=['DIF-006'], relation='ONE_TO_ONE',
                         left=[dict(condition='!Full && WR_REQ')], right=[dict(condition='WR_REQ')], sourceExcerpt=source)

            def handle(route):
                path = route.request.url
                if '/planner-workbench?' in path:
                    data = dict(available=True, meta=dict(planId='P', expected=1, shardCount=1), storedShards=1,
                        stats=dict(tasks=1, blocked=0, primaryTokens=0, supplementaryTokens=0, outputTokens=0),
                        items=[dict(id='T', status='PLANNED', shard='S')], total=1, nextOffset=None)
                elif '/run-workbench?' in path:
                    data = dict(shardDigest='S', initialized=False)
                else:
                    body = json.loads(route.request.post_data)
                    data = (dict(source, offset=1500, text='次の原文。', nextOffset=None)
                            if body['operation'] == 'compare-source' and body['payload']['offset'] else
                            dict(source, offset=0) if body['operation'] == 'compare-source' else
                            dict(groups=[group], previewDigest='D'))
                route.fulfill(json=dict(data=data))

            for pattern in ('**/api/v1/planner-workbench?*', '**/api/v1/run-workbench?*', '**/api/v1/run-action'):
                page.route(pattern, handle)
            page.goto(url, wait_until='domcontentloaded', timeout=120000)
            page.locator('details:has(#ai-planner-open) > summary').click()
            page.locator('#ai-planner-open').click()
            planner = page.get_by_role('dialog', name='AIタスク計画')
            planner.locator('tbody tr').first.click()
            planner.get_by_text('永続実行台帳・再開', exact=True).click()
            planner.locator('[data-run-load]').click()
            expect(planner.locator('[data-run-summary]')).to_contain_text('台帳未作成')
            planner.locator('[data-run-actor]').fill('reviewer')
            planner.locator('[data-run-reason]').fill('source review')
            planner.get_by_text('Pass 間の意味的差分', exact=True).click()
            planner.locator('[data-cmp-a]').fill('A')
            planner.locator('[data-cmp-b]').fill('B')
            planner.locator('[data-cmp-preview]').click()
            planner.locator('[data-cmp-rows] tr').first.click()
            expect(planner.locator('[data-cmp-source]')).to_contain_text('Fullでない場合')
            output = ROOT / 'evidence/browser/extraction-comparison-source'
            output.mkdir(parents=True, exist_ok=True)
            planner.locator('[data-cmp-source]').scroll_into_view_if_needed()
            for theme in ('dark', 'light'):
                page.evaluate('(light) => document.body.classList.toggle("light", light)', theme == 'light')
                page.screenshot(path=str(output / (theme + '.png')))
            planner.locator('[data-cmp-source-next]').click()
            expect(planner.locator('[data-cmp-source]')).to_contain_text('次の原文')
            planner.locator('[data-cmp-source-prev]').click()
            expect(planner.locator('[data-cmp-source]')).to_contain_text('Fullでない場合')
        finally:
            browser.close()
    print('Extraction comparison source: PASS')


if __name__ == '__main__':
    main()
