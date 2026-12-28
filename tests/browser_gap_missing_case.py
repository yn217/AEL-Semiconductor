"""Inspect an archived review when its original case has disappeared."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from gap_policy_fixture import install_gap_policy
import gap_workbench
from interaction_preview import gap_candidates


def main():
    output = ROOT / 'evidence/browser/gap-missing-case'
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        path = project / 'analysis/interaction-preview.json'
        data = json.loads(path.read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if any(
            'ANC-SPEC-003-A' in e['sourceAnchorRefs'] for e in c['expectations']))
        next(e for e in case['expectations'] if 'ANC-SPEC-003-A' in e['sourceAnchorRefs'])['value'] = ''
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
        install_gap_policy(project)
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            model = server.state.versions[0]
            gap = next(g for g in gap_candidates(model) if case['id'] in g['caseRefs'] and g['code'] == 'missing_value')
            view = gap_workbench.view(model, gap['id'])
            state = view['state']
            gap_workbench.submit(model, dict(id='GA-'+'A'*32, gapId=gap['id'], expectedRevision=state['revision'],
                expectedDigest=state['digest'], previousActionId=state['head'], snapshotId=model.snapshot_id,
                profileId=model.profile, action='confirm', reason='Checked original case', relatedRefs=[],
                actorId='reviewer', limitedScopeAcknowledged=True, confirmedByUser=True))
            data['cases'].remove(case)
            path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        for light in (False, True):
                            page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                            page.goto(f'http://127.0.0.1:{server.server_port}/')
                            if light:
                                menu = page.locator('details:has(#theme)')
                                menu.locator('summary').click()
                                page.locator('#theme').click()
                                if menu.evaluate('el => el.open'): menu.locator('summary').click()
                            page.locator('details:has(#interaction-preview-open) > summary').click()
                            page.locator('#interaction-preview-open').click()
                            dialog = page.get_by_role('dialog', name='動作組合せ候補')
                            dialog.locator(f'[data-gap-group="{gap["group"]}"]').click(timeout=30000)
                            item = dialog.locator(f'[data-gap-id="{gap["id"]}"]')
                            expect(item).to_be_visible(timeout=30000)
                            item.locator('..').get_by_role('button', name='手動レビュー').click()
                            expect(dialog.locator('[data-detail]')).to_contain_text('現行版の再確認を実行できません')
                            page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                            page.close()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
