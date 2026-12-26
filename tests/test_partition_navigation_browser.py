"""Opt-in browser regression for failed partition navigation.

Run with SAEL_BROWSER_TEST=1 and Playwright's msedge channel installed.
"""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

import benchmark_million_candidates as bench


@unittest.skipUnless(os.environ.get('SAEL_BROWSER_TEST') == '1', 'opt-in browser test')
class PartitionNavigationTest(unittest.TestCase):
    def test_failed_navigation_preserves_page_and_history(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'project'
            shutil.copytree(bench.ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '__pycache__'))
            server, model = bench.build(project, tmp)
            try:
                get, post = bench.make_client(server, model)
                key, _, _ = bench.approve_axes(model, get, post)
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page()
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details.command-menu > summary').filter(has_text='検証設計').click()
                        page.get_by_role('button', name='検証計画', exact=True).click()
                        dialog = page.locator('dialog.verification-plan')
                        label = f"{key['requirementId']} {key['acceptanceId']} BND"
                        dialog.locator(f'button[aria-label^="{label}"]').first.click()
                        dialog.locator('details > summary').filter(has_text='整数条件の分割候補').click()
                        boxes = dialog.locator('[data-saved] input[type=checkbox]')
                        boxes.nth(bench.AXES - 1).wait_for()
                        for i in range(boxes.count()):
                            boxes.nth(i).check()
                        space = dialog.locator('[data-space]')
                        dialog.locator('[data-explore]').click()
                        dialog.locator('[data-space][data-start="0"]').wait_for()
                        dialog.locator('[data-forward]').click()
                        dialog.locator('[data-space][data-start="50"]').wait_for()
                        page.route('**/api/v1/partition-explore',
                                   lambda route: route.fulfill(status=503, json={'message': 'temporary failure'}), times=1)
                        dialog.locator('[data-back]').click()
                        dialog.locator('[data-seek-message]').get_by_text('temporary failure').wait_for()
                        self.assertEqual(space.get_attribute('data-start'), '50')
                        self.assertTrue(dialog.locator('[data-back]').is_enabled())
                        dialog.locator('[data-back]').click()
                        dialog.locator('[data-space][data-start="0"]').wait_for()
                        self.assertTrue(dialog.locator('[data-back]').is_disabled())
                    finally:
                        browser.close()
            finally:
                server.shutdown()
