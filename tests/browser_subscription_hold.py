"""Exercise provider hold controls with isolated API responses."""
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport=dict(width=1600, height=1000))
            released = []

            def handle(route):
                path = route.request.url
                if '/planner-workbench?' in path:
                    data = dict(available=True, meta=dict(planId='P', expected=1, shardCount=1), storedShards=1,
                        stats=dict(tasks=1, blocked=0, primaryTokens=0, supplementaryTokens=0, outputTokens=0),
                        items=[dict(id='T', status='PLANNED', shard='S')], total=1, nextOffset=None)
                elif '/run-workbench?' in path:
                    data = dict(shardDigest='S', initialized=True, state='RETRY_WAIT',
                        completionPreview=dict(expected=2, processed=1, remaining=1, unresolvedTasks=1),
                        subscriptionHistory=[dict(attempt='A', generation=1, state='failed')],
                        subscriptionHolds=[] if released else [dict(providerId='fixture', token='hold', reason='QUOTA_EXHAUSTED')])
                else:
                    body = json.loads(route.request.post_data)
                    if body['operation'] == 'plan-completion-preview':
                        data = dict(missing=[dict(task_id='T', key='K', state='RETRY_WAIT')], nextOffset=None)
                    elif body['operation'] == 'plan-close-preview':
                        data = dict(eligible=False, previewDigest='not-ready')
                    elif body['operation'] == 'result-review-inspect':
                        data = dict(version=0, authorKnown=True, state='PENDING')
                    elif body['operation'] == 'result-review-preview':
                        data = dict(previewDigest='review-preview', state='APPROVED')
                    elif body['operation'] == 'result-review-commit':
                        data = dict(state='APPROVED', applied=True)
                    else:
                        released.append(body)
                        data = dict(released=True)
                route.fulfill(json=dict(data=data))

            for pattern in ('**/api/v1/planner-workbench?*', '**/api/v1/run-workbench?*', '**/api/v1/run-action'):
                page.route(pattern, handle)
            page.goto(url, wait_until='domcontentloaded', timeout=120000)
            page.locator('details:has(#ai-planner-open) > summary').click()
            page.locator('#ai-planner-open').click()
            planner = page.get_by_role('dialog', name='AIタスク計画')
            planner.locator('tbody tr').first.click()
            planner.get_by_text('永続実行台帳・再開', exact=True).evaluate('(el) => { el.parentElement.open = true }')
            planner.locator('[data-run-load]').click()
            planner.get_by_text('外部 AI の実行履歴', exact=False).click()
            button = planner.get_by_role('button', name='提供元の停止を解除')
            expect(button).to_be_visible()
            planner.locator('[data-run-actor]').fill('reviewer')
            planner.locator('[data-run-reason]').fill('quota restored')
            page.once('dialog', lambda dialog: dialog.accept())
            button.click()
            expect(button).to_have_count(0)
            assert released[0]['payload'] == dict(token='hold')
            planner.get_by_text('計画終了判定', exact=False).click()
            planner.get_by_role('button', name='未処理の次ページを表示').click()
            expect(planner.locator('[data-run-summary] pre').first).to_contain_text('RETRY_WAIT')
            planner.get_by_role('button', name='終了操作を確認').click()
            expect(planner.get_by_role('button', name='計画を終了')).to_be_disabled()
            planner.get_by_text('AI結果の人間レビュー', exact=True).click()
            planner.get_by_label('結果のキー').fill('K')
            planner.get_by_role('button', name='根拠と版を取得').click()
            planner.get_by_role('button', name='判断をプレビュー').click()
            page.once('dialog', lambda dialog: dialog.accept())
            planner.get_by_role('button', name='判断を記録').click()
            expect(planner.locator('[data-run-summary] pre').last).to_contain_text('APPROVED')
            if output := os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(output)
                directory.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(directory / 'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory / 'light.png'))
        finally:
            browser.close()


if __name__ == '__main__':
    main()
