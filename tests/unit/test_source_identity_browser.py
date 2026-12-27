"""Opt-in Workbench source correspondence and review browser test."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import unittest

import benchmark_million_candidates as bench
from source_identity import SourceLedger, manifest_digest
from source_identity_view import LEDGER
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_source_identity import doc


@unittest.skipUnless(os.environ.get('SAEL_BROWSER_TEST') == '1', 'opt-in browser test')
class SourceIdentityBrowserTest(unittest.TestCase):
    def test_compare_and_review(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'project'
            shutil.copytree(bench.ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '__pycache__'))
            spec = project / 'specs/identity.md'
            spec.write_text('Hold two cycles', encoding='utf8')
            digest = hashlib.sha256(spec.read_bytes()).hexdigest()
            group_spec = project / 'specs/group.md'
            group_spec.write_text('Write受理時はPointerを更新し、\n最終アドレスの場合は先頭に戻る。', encoding='utf8')
            db = project / LEDGER
            db.parent.mkdir(parents=True)
            ledger = SourceLedger(db)
            try:
                a = doc([('P', 'PARAGRAPH', 'Hold one cycle', None)])
                ra = ('A', manifest_digest(a))
                ledger.commit(ledger.preview('DOC', ra, a, 'old'), a, 'old')
                b = doc([('P', 'PARAGRAPH', 'Hold two cycles', None)])
                rb = ('B', manifest_digest(b))
                ledger.commit(ledger.preview('DOC', rb, b, digest, ra), b, digest)
                old_id = ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='A'").fetchone()[0]
                whole = doc([('A', 'PARAGRAPH', 'Write受理時はPointerを更新し、最終アドレスの場合は先頭に戻る。', None)])
                parts = doc([('B', 'PARAGRAPH', 'Write受理時はPointerを更新し、', None),
                             ('C', 'PARAGRAPH', '最終アドレスの場合は先頭に戻る。', None)])
                ga, gb = ('A', manifest_digest(whole)), ('B', manifest_digest(parts))
                group_hash = hashlib.sha256(group_spec.read_bytes()).hexdigest()
                ledger.commit(ledger.preview('DOC-GROUP', ga, whole, 'group-a'), whole, 'group-a')
                ledger.commit(ledger.preview('DOC-GROUP', gb, parts, group_hash, ga), parts, group_hash)
            finally:
                ledger.close()
            server, model = bench.build(project, tmp)
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                        errors = []
                        page.on('pageerror', lambda e: errors.append(str(e)))
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('#source-identity-open').wait_for(state='attached', timeout=15000)
                        def open_compare():
                            page.get_by_text('変更レビュー', exact=True).click()
                            page.locator('#source-identity-open').click()
                            d = page.locator('dialog.source-identity-view')
                            try:
                                d.locator('[data-compare]:enabled').wait_for(timeout=7000)
                            except Exception:
                                self.fail('Workbench status: ' + d.locator('[data-status]').inner_text() + ' · ' + repr(errors))
                            d.locator('[data-compare]').click()
                            d.locator('tbody tr').filter(has_text='Hold two cycles').locator('button').click()
                            return d
                        dialog = open_compare()
                        directory = os.environ.get('SAEL_SCREENSHOT_DIR')
                        if directory:
                            out = Path(directory)
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / 'source-identity-dark.jpg'), type='jpeg', quality=80)
                            dialog.locator('[data-close]').click()
                            page.get_by_text('表示', exact=True).click()
                            page.locator('#theme').click()
                            dialog = open_compare()
                            page.screenshot(path=str(out / 'source-identity-light.jpg'), type='jpeg', quality=80)
                        form = dialog.locator('form')
                        form.locator('[name=decision]').select_option(old_id)
                        form.locator('[name=sourcePath]').fill('specs/identity.md')
                        form.locator('[name=actor]').fill('reviewer')
                        form.locator('[name=reason]').fill('Same requirement')
                        form.locator('button').click()
                        dialog.locator('[data-status]').filter(has_text='レビューを保存しました').wait_for()
                        dialog.locator('[data-doc]').select_option('DOC-GROUP')
                        dialog.locator('[data-relation]').select_option('SPLIT')
                        dialog.locator('tbody tr').filter(has_text='Write受理時').first.locator('button').click()
                        dialog.get_by_role('button', name='分割・統合の組を確認').click()
                        group_form = dialog.locator('form')
                        group_form.locator('[name=sourcePath]').fill('specs/group.md')
                        group_form.locator('[name=actor]').fill('reviewer')
                        group_form.locator('[name=reason]').fill('Confirmed split')
                        group_form.locator('button').click()
                        dialog.locator('[data-status]').filter(has_text='レビューを保存しました').wait_for()
                    finally:
                        browser.close()
                ledger = SourceLedger(db)
                try:
                    self.assertEqual(ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='B'").fetchone()[0], old_id)
                finally:
                    ledger.close()
            finally:
                server.shutdown()
