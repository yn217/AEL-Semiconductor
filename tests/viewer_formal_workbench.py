"""Focused browser exercise of a locally source-bound formal model."""
from pathlib import Path
import gc
import os
import shutil
import sys
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import formal_workbench_gateway as gateway
import model_loader
import serve
from source_coverage_store import SourceCoverageStore
from source_identity import SourceLedger, element, manifest_digest


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / 'fixture',
                                  ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', 'coverage'))
        model = model_loader.load(project)
        directory = project / '.sael' / 'coverage'
        directory.mkdir(parents=True, exist_ok=True)
        identity = SourceLedger(directory / 'identity.sqlite3')
        elements = [element('E', 'PARAGRAPH', 'Write updates pointer.', {'line': 1})]
        revision = ('R', manifest_digest(elements))
        identity.commit(identity.preview('D', revision, elements, 'hash'), elements, 'hash')
        occurrence = identity.db.execute('SELECT occurrence_id FROM occurrences').fetchone()[0]
        identity.db.close()
        scope = dict(coverageScopeId='C', projectId='P', snapshotId=model.snapshot_id, profileId=model.profile,
                     inventoryDigest='i', decompositionDigest='d', policyVersion='v', denominatorState='PROVISIONAL',
                     documents=[dict(sourceId='D', revisionId='R', sha256='hash', registration='REGISTERED')],
                     units=[dict(unitRef='U', sourceId='D', kind='markdown-range', decomposition='COMPLETE', elementCount=1)],
                     entries=[dict(entryId='E', occurrenceId=occurrence, sourceId='D', unitRef='U',
                                   processingRole='PRIMARY', processingState='PENDING')])
        ledger = SourceCoverageStore(directory / 'source.sqlite3')
        ledger.save_scope(scope, 'fixture', 'browser fixture'); ledger.close()
        spec = dict(types={'a': {'kind': 'bool'}}, evidence=[dict(id='e', occurrenceId=occurrence, start=0,
                    quote='Write updates pointer.')], assumptions=[], approximation='UNKNOWN',
                    obligations=[dict(id='F', kind='SAT', origin='EXPLICIT', evidenceRefs=['e'],
                                      terms=dict(condition=dict(op='var', name='a')))])
        def call(op, actor='author', **payload):
            return gateway.dispatch(project, model.snapshot_id, model.profile, op, dict(scopeId='C', **payload), actor, 'fixture')
        token = call('formal-preview', **spec)['previewDigest']
        dg = call('formal-save', spec=spec, previewDigest=token)['modelDigest']
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.daemon_threads = False; server.project = project
            threading.Thread(target=server.serve_forever, daemon=True).start()
            executable = os.environ.get('CHROMIUM_EXECUTABLE')
            browser = pw.chromium.launch(headless=True, **(
                {'executable_path': executable} if executable else {'channel': 'msedge'}))
            try:
                page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                button = page.locator('#formal-verification-open'); expect(button).to_be_attached(timeout=30000)
                for menu in button.locator('xpath=ancestor::details').all():
                    if not menu.evaluate('e => e.open'): menu.locator('summary').first.click()
                button.click()
                page.get_by_role('button', name='ローカル形式検査 Workbench').click()
                dialog = page.get_by_role('dialog', name='ローカル形式検査 Workbench')
                dialog.locator('[data-models] button').first.click(timeout=30000)
                dialog.get_by_role('button', name='F · SAT · NOT_RUN').click()
                expect(dialog.locator('[data-source]')).to_contain_text('Write updates pointer.')
                dialog.locator('[data-actor]').fill('reviewer'); dialog.locator('[data-reason]').fill('checked')
                dialog.locator('[data-assumption-check]').click()
                dialog.locator('[data-check-execute]').click()
                expect(dialog.locator('[data-assumption-status]')).to_contain_text('SAT', timeout=30000)
                dialog.locator('[data-review]').click()
                expect(dialog.locator('[data-approve]')).to_be_enabled(timeout=30000)
                dialog.locator('[data-approve]').click()
                expect(dialog.locator('[data-run]')).to_be_enabled(timeout=30000)
                dialog.locator('[data-run]').click()
                dialog.locator('[data-run-execute]').click()
                expect(dialog.locator('[data-obligations]')).to_contain_text('F · SAT · SAT', timeout=30000)
                dialog.locator('[data-execution-history]').click()
                expect(dialog.locator('[data-execution-log]')).to_contain_text('COMPLETED')
                dialog.locator('[data-obligations] button').first.click()
                dialog.locator('[data-result-decision]').select_option('APPROVE')
                dialog.locator('[data-result-preview]').click()
                expect(dialog.locator('[data-result-confirm]')).to_be_visible()
                evidence = Path('evidence/browser/formal-execution-history')
                evidence.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(evidence / 'light.png'))
                dialog.locator('[data-result-commit]').click()
                expect(dialog.locator('[data-result-review-status]')).to_contain_text('APPROVE')
                dialog.locator('[data-close]').click()
                page.locator('#formal-verification-view [data-close]').click()
                page.locator('summary').filter(has_text='表示').first.click()
                page.locator('#theme').click()
                button.evaluate('(b)=>b.click()')
                page.get_by_role('button', name='ローカル形式検査 Workbench').click()
                dialog = page.get_by_role('dialog', name='ローカル形式検査 Workbench')
                dialog.locator('[data-models] button').first.click()
                dialog.locator('[data-obligations] button').first.click()
                expect(dialog.locator('[data-result-review-status]')).to_contain_text('APPROVE')
                page.screenshot(path=str(evidence / 'dark.png'))
            finally:
                browser.close(); server.shutdown()
        gc.collect()  # Release SQLite cursor finalizers before Windows removes the fixture.


if __name__ == '__main__':
    main()
