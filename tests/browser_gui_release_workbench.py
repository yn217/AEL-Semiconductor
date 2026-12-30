"""Headless GUI release backup, restore and semantic theme check."""
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
import serve
from browser_spec_edit_review import open_command


def main():
    with TemporaryDirectory() as tmp:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'fifo',
                                  ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        (project / '.sael-workbench').mkdir(exist_ok=True)
        shutil.copyfile(ROOT / 'tests/contracts/gui-usability-study-synthetic.json', project / '.sael-workbench/study.json')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            path = project / '.sael/coverage/source.sqlite3'
            path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(path)
            try:
                with db:
                    db.execute('CREATE TABLE test(value TEXT)')
                    db.execute("INSERT INTO test VALUES ('kept')")
            finally:
                db.close()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(headless=True, executable_path=os.environ.get('CHROMIUM_EXECUTABLE'),
                        channel=None if os.environ.get('CHROMIUM_EXECUTABLE') else 'msedge')
                    try:
                        page = browser.new_page(viewport={'width': 1440, 'height': 900})
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        open_command(page, 'GUI 受入・移行')
                        dialog = page.get_by_role('dialog', name='GUI 受入・移行')
                        dialog.get_by_text('受入試験候補').click()
                        dialog.locator('[data-candidates]').click()
                        dialog.get_by_label('対象 Issue').select_option('644')
                        expect(dialog.locator('[data-candidate-result]')).to_contain_text('SC-T20')
                        dialog.get_by_label('対象 Issue').select_option('672')
                        expect(dialog.locator('[data-candidate-result]')).to_contain_text('NEEDS_EXPECTATION')
                        dialog.get_by_role('button', name='次へ').click()
                        expect(dialog.locator('[data-candidate-result]')).to_contain_text('MG-T60')
                        dialog.get_by_text('利用評価の集計').click()
                        dialog.locator('[data-study]').fill('.sael-workbench/study.json')
                        dialog.locator('[data-study-run]').click()
                        expect(dialog.locator('[data-study-result]')).to_contain_text('synthetic')
                        expect(dialog.locator('[data-study-result] table')).to_have_count(2)
                        expect(dialog.get_by_text('視線集計（校正済み・同意済みのみ）')).to_be_visible()
                        evidence = os.environ.get('SAEL_UI_EVIDENCE')
                        if evidence:
                            Path(evidence).mkdir(parents=True, exist_ok=True)
                            for light in (False, True):
                                page.evaluate("light => document.body.classList.toggle('light',light)", light)
                                page.screenshot(path=str(Path(evidence) / ('light.png' if light else 'dark.png')))
                        dialog.get_by_text('時間・操作・対応比較の集計').click()
                        expect(dialog.locator('[data-study-result] pre').filter(has_text='completedTimeSeconds')).to_be_visible()
                        dialog.locator('[data-reason]').fill('rollback rehearsal')
                        dialog.locator('[data-paths]').fill('.sael/coverage/source.sqlite3')
                        dialog.locator('[data-backup-preview]').click()
                        expect(dialog.locator('[data-backup]')).to_be_enabled()
                        dialog.locator('[data-backup]').click()
                        expect(dialog.locator('[data-result]')).to_contain_text('backupId')
                        ident = json.loads(dialog.locator('[data-result]').inner_text())['backupId']
                        dialog.locator('[data-id]').fill(ident)
                        dialog.locator('[data-restore-preview]').click()
                        expect(dialog.locator('[data-restore]')).to_be_enabled()
                        dialog.locator('[data-restore]').click()
                        expect(dialog.locator('[data-result]')).to_contain_text('restoreId')
                        assert path.exists()
                        dialog.locator('[data-close]').click()
                        for light in (False, True):
                            page.evaluate("(light) => document.body.classList.toggle('light',light)", light)
                            colors = page.evaluate("""() => {
                              const node=document.createElement('span');document.body.append(node)
                              const read=name=>{node.style.color='var(--'+name+')';return getComputedStyle(node).color}
                              const result=Object.fromEntries(['surface-panel','text-primary','text-secondary',
                                'status-pass','status-warning','status-fail','status-ai'].map(k=>[k,read(k)]))
                              node.remove();return result
                            }""")
                            def luminance(color):
                                import re
                                values = [int(x)/255 for x in re.findall(r'\d+', color)[:3]]
                                values = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in values]
                                return sum(a*b for a,b in zip(values, (.2126,.7152,.0722)))
                            bg = luminance(colors['surface-panel'])
                            for name, color in colors.items():
                                if name == 'surface-panel':
                                    continue
                                fg = luminance(color)
                                assert (max(bg,fg)+.05)/(min(bg,fg)+.05) >= 4.5, (light, name, color)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
    print('GUI release and theme checks: PASS')


if __name__ == '__main__':
    main()
