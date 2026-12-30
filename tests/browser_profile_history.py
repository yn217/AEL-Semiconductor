"""#133: Follow, matrix history and profile switching on an isolated project."""
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def project_settings(page):
    page.locator('.command-menu').filter(has=page.locator('#project-open')).locator('summary').click()
    page.locator('#project-open').click()
    dialog = page.get_by_role('dialog', name='プロジェクトと表示設定')
    expect(dialog.locator('[data-projects]')).to_be_enabled(timeout=30000)
    return dialog


def switch_profile(page, profile):
    dialog = project_settings(page)
    dialog.locator('[data-projects]').select_option('0')
    dialog.locator('[data-project-profile]').select_option(profile)
    old_url = page.url.split('#')[0]
    dialog.locator('[data-open-project]').click()
    page.wait_for_function('url => location.origin + "/" !== url', arg=old_url, timeout=60000)
    # An alternate profile can legitimately have no approved source links.
    expect(page.locator('#jump option').first).to_be_attached(timeout=60000)
    dialog = project_settings(page)
    expect(dialog.locator('[data-profile]')).to_have_text(profile)
    dialog.locator('[data-close]').click()


def state(page):
    return page.evaluate("""() => {
      const q=new URLSearchParams(location.hash.slice(1));
      return {profile:q.get('profile'), requirement:document.querySelector('#jump').value,
        comparison:document.querySelector('#right-kind').value,
        specTab:document.querySelector('#spec-tabs button.on')?.textContent,
        artifactTab:document.querySelector('#artifact-tabs button.on')?.textContent,
        follow:document.querySelector('#follow').getAttribute('aria-pressed')};
    }""")


def main():
    with TemporaryDirectory() as folder:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(folder) / 'fifo',
                                 ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        config = project / 'sael.project.yaml'
        data = json.loads(config.read_text(encoding='utf8'))
        data['profiles'].append(dict(data['profiles'][0], id='wide',
                                     parameterOverrides={'WIDTH': '64', 'DEPTH': '16'}))
        config.write_text(json.dumps(data), encoding='utf8')
        # The fixture's original records are scoped only to default. Make the
        # shared requirements and links applicable to both configurations.
        for path in (project / '.sael').rglob('*.json'):
            record = json.loads(path.read_text(encoding='utf8'))
            changed = False
            for obj, field in ((record, 'profiles'), (record, 'scope'),
                               (record.get('applicability', {}), 'profiles')):
                if isinstance(obj, dict) and isinstance(obj.get(field), list) and 'default' in obj[field]:
                    obj[field].append('wide')
                    changed = True
            if changed:
                path.write_text(json.dumps(record, ensure_ascii=False), encoding='utf8')
        process = subprocess.Popen([sys.executable, '-B', '-u', str(ROOT / 'sael.py'), '--project', str(project),
                                    'serve', '--no-open', '--port', '0'], cwd=ROOT,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf8')
        lines = queue.Queue()
        def read_output():
            for line in process.stdout:
                lines.put(line)
        Thread(target=read_output, daemon=True).start()
        try:
            while True:
                line = lines.get(timeout=90)
                match = re.search(r'http://127\.0\.0\.1:\d+/', line)
                if match:
                    break
                if process.poll() is not None:
                    raise RuntimeError('Workbench failed to start: ' + line)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1440, 'height': 900})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(match.group())
                    expect(page.locator('#spec .raw').first).to_be_attached(timeout=60000)
                    page.locator('#jump').select_option('REQ-FIFO-002')
                    if not page.locator('#follow').is_visible():
                        page.locator('#work-overflow summary').click()
                    if page.locator('#follow').get_attribute('aria-pressed') == 'true':
                        page.locator('#follow').click()
                    expect(page.locator('#follow')).to_have_attribute('aria-pressed', 'false')
                    page.locator('#spec').evaluate('e => {e.scrollTop=80}')
                    position = page.locator('#spec').evaluate('e => e.scrollTop')
                    assert position > 0
                    page.locator('#rtl').evaluate('e => {e.scrollTop=120}')
                    right_position = page.locator('#rtl').evaluate('e => e.scrollTop')
                    assert right_position > 0
                    assert page.locator('#spec').evaluate('e => e.scrollTop') == position
                    page.locator('#follow').click()
                    expect(page.locator('#follow')).to_have_attribute('aria-pressed', 'true')
                    assert page.locator('#spec').evaluate('e => e.scrollTop') == position
                    assert page.locator('#rtl').evaluate('e => e.scrollTop') == right_position
                    page.evaluate('() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
                    assert page.locator('#spec').evaluate('e => e.scrollTop') == position
                    assert page.locator('#rtl').evaluate('e => e.scrollTop') == right_position
                    page.wait_for_function("new URLSearchParams(location.hash.slice(1)).get('req')==='REQ-FIFO-002'")
                    if os.environ.get('SAEL_FOLLOW_EVIDENCE') == '1':
                        evidence = ROOT / 'evidence/browser/follow-toggle'
                        evidence.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(evidence / 'follow-dark.png'))
                        page.locator('.command-menu').filter(has=page.locator('#theme')).locator('summary').click()
                        page.locator('#theme').click()
                        page.screenshot(path=str(evidence / 'follow-light.png'))
                        page.locator('.command-menu').filter(has=page.locator('#theme')).locator('summary').click()
                        page.locator('#theme').click()
                    before = state(page)
                    assert before['profile'] == 'default', before
                    page.locator('.command-menu').filter(has=page.locator('#matrix-open')).locator('summary').click()
                    page.locator('#matrix-open').click()
                    matrix = page.locator('#matrix')
                    matrix.locator('input[type=search]').fill('REQ-FIFO-003-A')
                    matrix.locator('tbody tr').filter(has_text='REQ-FIFO-003-A').first.get_by_role(
                        'button', name='仕様とパタンを比較').click()
                    expect(page.locator('#jump')).to_have_value('REQ-FIFO-003-A')
                    expect(page.locator('#right-kind')).to_have_value('pattern')
                    page.wait_for_function("new URLSearchParams(location.hash.slice(1)).get('req')==='REQ-FIFO-003-A'")
                    compared = state(page)
                    assert compared['profile'] == 'default', compared
                    page.go_back()
                    expect(page.locator('#jump')).to_have_value(before['requirement'])
                    expect(page.locator('#right-kind')).to_have_value(before['comparison'])
                    page.wait_for_function("new URLSearchParams(location.hash.slice(1)).get('req')==='REQ-FIFO-002'")
                    assert state(page) == before, (state(page), before)
                    page.go_forward()
                    expect(page.locator('#jump')).to_have_value(compared['requirement'])
                    expect(page.locator('#right-kind')).to_have_value(compared['comparison'])
                    original_hash = page.evaluate('location.hash')
                    switch_profile(page, 'wide')
                    # A link from the old profile cannot silently select its requirement here.
                    initial = page.locator('#jump').input_value()
                    other = 'REQ-FIFO-002' if initial != 'REQ-FIFO-002' else 'REQ-FIFO-003-A'
                    mismatch = page.evaluate('''([hash,req]) => {
                      const q=new URLSearchParams(hash.slice(1));q.set('req',req);return '#'+q;
                    }''', [original_hash, other])
                    page.goto(page.url.split('#')[0] + mismatch)
                    expect(page.locator('#notice')).to_contain_text('プロファイル')
                    assert page.locator('#jump').input_value() != other
                    switch_profile(page, 'default')
                    resume = page.locator('#work-guide [data-resume]')
                    expect(resume).to_be_visible(timeout=30000)
                    resume.click()
                    expect(page.locator('#jump')).to_have_value(compared['requirement'])
                    expect(page.locator('#right-kind')).to_have_value(compared['comparison'])
                    page.wait_for_function("new URLSearchParams(location.hash.slice(1)).get('profile')==='default'")
                    assert not errors, errors
                    print('AT-006 / AT-019 profile switching and restoration: PASS')
                finally:
                    browser.close()
        finally:
            process.terminate()
            process.wait(timeout=20)
            process.stdout.close()


if __name__ == '__main__':
    main()
