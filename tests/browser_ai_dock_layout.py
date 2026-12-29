"""Check AI dock placement keeps the comparison body and responsive fallback in a browser."""
import os
from pathlib import Path
from browser_pattern_sections import fixture_server, sync_playwright

EMIT = """async () => {
  const s = await (await fetch('/api/snapshot')).json()
  window.dispatchEvent(new CustomEvent('sael:ai-review', {detail: {snapshotId: s.snapshotId, profileId: s.profileId,
    requirementId: document.querySelector('#jump').value, targetId: 'T-1', inputDigest: 'd1', modelId: 'm1',
    verdict: 'supported', summary: 'Layout candidate', limitations: [], findings: [],
    freshness: {state: 'stale', changed: ['rtl'], missing: []}}}))
}"""


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url)
            page.wait_for_function("() => document.querySelector('#jump') && document.querySelector('#jump').value")
            page.locator('#ai-dock-toggle').click()
            dock = page.locator('#ai-review-dock')
            right = dock.locator('[data-ai-right]')
            assert right.is_enabled()
            right.click()
            page.wait_for_function("() => document.querySelector('#ai-review-dock').dataset.placement === 'right'")
            workspace = page.locator('#workspace').bounding_box()
            panel = dock.bounding_box()
            assert panel['x'] >= workspace['x'] + workspace['width'] - 2, (workspace, panel)
            page.evaluate(EMIT)
            dock.get_by_role('button', name='新しい回答を表示').click()
            dock.get_by_text('Layout candidate').first.wait_for()
            dock.locator('[data-freshness="stale"]').wait_for()
            page.evaluate("""() => {
              const id=document.querySelector('#jump').value;
              fetch('/api/snapshot').then(r=>r.json()).then(s=>window.dispatchEvent(new CustomEvent('sael:ai-review',
                {detail:{snapshotId:s.snapshotId,profileId:s.profileId,requirementId:id,targetId:'T-1',inputDigest:'d1',
                  modelId:'m2',verdict:'contradicted',summary:'Second candidate',limitations:[],findings:[]}})))
            }""")
            dock.get_by_role('button', name='新しい回答を表示').click()
            dock.get_by_text('結論不一致', exact=False).wait_for()
            assert dock.locator('textarea').count() == 0
            page.evaluate("""async () => {
              const s=await (await fetch('/api/snapshot')).json()
              window.dispatchEvent(new CustomEvent('sael:ai-review',{detail:{
                snapshotId:s.snapshotId,profileId:s.profileId,requirementId:document.querySelector('#jump').value,
                targetId:'T-1',inputDigest:'d1',modelId:'m2',attemptId:'retry',
                verdict:'supported',summary:'Retry candidate',limitations:[],findings:[]}}))
            }""")
            dock.get_by_role('button', name='新しい回答を表示').click()
            dock.get_by_text('Retry candidate').first.wait_for()
            dock.get_by_text('Second candidate').first.wait_for()
            if output := os.environ.get('SAEL_UI_EVIDENCE'):
                directory=Path(output)
                directory.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(directory/'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory/'light.png'))

            def comparison_visible():
                box = page.locator('#workspace').bounding_box()
                return box['width'] >= 776 and box['height'] > 100

            assert comparison_visible()
            dock.get_by_role('button', name='最大化', exact=True).click()
            page.wait_for_function("() => document.querySelector('#ai-review-dock').classList.contains('maximized')")
            assert 'Layout candidate' in dock.inner_text()
            dock.get_by_role('button', name='元に戻す', exact=True).click()
            assert not dock.evaluate("el => el.classList.contains('maximized')")
            assert comparison_visible()
            page.set_viewport_size({'width': 950, 'height': 800})
            dock.locator('[data-ai-width-hint]').wait_for(state='visible')
            assert dock.get_attribute('data-placement') == 'right'
            assert right.is_disabled()
            assert 'Layout candidate' in dock.inner_text()
            assert page.locator('#workspace').is_visible()
            dock.get_by_role('button', name='下', exact=True).click()
            page.wait_for_function("() => document.querySelector('#ai-review-dock').dataset.placement === 'bottom'")
            page.set_viewport_size({'width': 1440, 'height': 900})
            assert dock.get_attribute('data-placement') == 'bottom'
            right.click()
            page.wait_for_function("() => document.querySelector('#ai-review-dock').dataset.placement === 'right'")
            assert comparison_visible()
            assert not errors, errors
            print('AI dock responsive placement: PASS')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
