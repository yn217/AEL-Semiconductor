"""Focused Edge Workbench check for read-only design decisions.

Pass --screenshots DIR to retain light/dark evidence for the fixed fixture.
"""
import argparse
import json
from pathlib import Path
import sys
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from playwright.sync_api import sync_playwright, expect


def main(screenshots=None):
    project = ROOT / 'examples/sync_fifo'
    candidate = dict(kind='DesignDecision', id='DD-FIFO-FULL', revision=1, owner='designer',
                     title='Full write policy', profileId='RTL', componentRef='SYNC_FIFO', instancePath=None,
                     assumptionRefs=[], question='Write when full?',
                     alternatives=[dict(id='DROP', description='Reject write', tradeoffs='', disposition='selected'),
                                   dict(id='OVER', description='Overwrite', tradeoffs='loses data', disposition='rejected')],
                     selectedAlternativeId='DROP', rationale='Data must not be lost',
                     requirementRefs=['REQ-FIFO-003'], sourceAnchorRefs=['ANC-RTL-RD-ACCEPT'], supersedesRef=None)
    with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = project
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport=dict(width=1440, height=900))
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_default_timeout(10000)
            page.goto(f'http://127.0.0.1:{server.server_port}/', wait_until='domcontentloaded', timeout=30000)
            page.locator('summary').filter(has_text='仕様漏れ探索').click()
            page.get_by_role('button', name='設計判断', exact=True).click()
            dialog = page.get_by_role('dialog', name='設計判断')
            expect(dialog).to_be_visible()
            dialog.locator('[data-input] summary').click()
            dialog.locator('[data-records]').fill(json.dumps([candidate]))
            dialog.locator('[data-load]').click()
            expect(dialog.locator('[data-decision-id="DD-FIFO-FULL"]')).to_contain_text('Data must not be lost')
            if screenshots:
                screenshots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshots / 'design-decisions-dark.png'))
            dialog.locator('[data-close]').click()
            page.locator('summary').filter(has_text='表示').first.click()
            page.locator('#theme').click()
            page.locator('summary').filter(has_text='仕様漏れ探索').click()
            page.get_by_role('button', name='設計判断', exact=True).click()
            expect(dialog.locator('[data-decision-id="DD-FIFO-FULL"]')).to_be_visible()
            if screenshots:
                page.screenshot(path=str(screenshots / 'design-decisions-light.png'))
            dialog.locator('button').filter(has_text='ANC-RTL-RD-ACCEPT').click()
            expect(dialog).not_to_be_visible()
            page.locator('summary').filter(has_text='仕様漏れ探索').click()
            page.get_by_role('button', name='設計判断', exact=True).click()
            dialog.locator('[data-input] summary').click()
            dialog.locator('[data-records]').fill('{')
            dialog.locator('[data-load]').click()
            expect(dialog.locator('[data-status]')).to_contain_text('JSON')
        except Exception:
            print('Page errors:', ascii(errors))
            raise
        finally:
            browser.close()
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    main(parser.parse_args().screenshots)
