"""Workspace restoration must wait for current access verification."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, expect
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]
HOLD = """() => {
  if (!sessionStorage.getItem('hold-workspace-access')) return;
  const original = window.fetch.bind(window);
  window.fetch = (input, options) => {
    const path = new URL(typeof input === 'string' ? input : input.url, location.href).pathname;
    if (path !== '/api/v1/snapshots/current') return original(input, options);
    return new Promise(resolve => { window.releaseWorkspaceAccess = () =>
      resolve(new Response('{}', {status: Number(sessionStorage.getItem('workspace-access-status') || 403),
        headers: {'Content-Type':'application/json'}})); });
  };
}"""


def main():
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '*.sqlite3'))
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 900})
                page.add_init_script('(' + HOLD + ')()')
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-002')
                page.wait_for_function("""() => Object.keys(sessionStorage).some(k =>
                  k.startsWith('sael:workspace:v1:') &&
                  JSON.parse(sessionStorage.getItem(k)).filters?.selectionId === 'REQ-FIFO-002')""")
                page.evaluate("""() => {
                  const key=Object.keys(sessionStorage).find(k=>k.startsWith('sael:workspace:v1:'));
                  const state=JSON.parse(sessionStorage.getItem(key));
                  state.layoutMode='stacked';
                  sessionStorage.setItem(key,JSON.stringify(state));
                  sessionStorage.setItem('hold-workspace-access','1');
                }""")
                saved = page.evaluate("""() => {
                  const key=Object.keys(sessionStorage).find(k=>k.startsWith('sael:workspace:v1:'));
                  return [key,sessionStorage.getItem(key)];
                }""")
                page.reload()
                page.wait_for_function('() => !!window.releaseWorkspaceAccess')
                expect(page.locator('#workspace')).not_to_have_class(__import__('re').compile(r'\bstacked\b'))
                page.evaluate('() => window.releaseWorkspaceAccess()')
                expect(page.get_by_role('alert')).to_be_visible()
                expect(page.locator('#workspace')).to_have_count(0)
                # A temporary outage must preserve the original session until
                # the user explicitly replaces it.
                page.evaluate("""([key,value]) => {
                  sessionStorage.setItem(key,value);
                  sessionStorage.setItem('workspace-access-status','503');
                }""", saved)
                page.reload()
                page.wait_for_function('() => !!window.releaseWorkspaceAccess')
                page.evaluate('() => window.releaseWorkspaceAccess()')
                expect(page.get_by_role('status').filter(has_text='保存した作業位置を保持')).to_be_visible()
                page.locator('#split-orientation').click()
                page.wait_for_timeout(600)
                assert page.evaluate('(key) => sessionStorage.getItem(key)', saved[0]) == saved[1]
                page.get_by_role('button', name='現在の位置を保存').click()
                page.wait_for_function("""([key,value]) => sessionStorage.getItem(key)!==value""", arg=saved)
                # Invalid JSON must survive layout observers until explicitly replaced.
                page.evaluate("""key => {
                  sessionStorage.removeItem('hold-workspace-access')
                  sessionStorage.setItem('corrupt-workspace-key',key)
                }""", saved[0])
                page.add_init_script("""(() => {
                  const key=sessionStorage.getItem('corrupt-workspace-key')
                  if(key){sessionStorage.setItem(key,'{broken');sessionStorage.removeItem('corrupt-workspace-key')}
                })()""")
                page.reload()
                expect(page.get_by_role('button', name='現在の位置を保存')).to_be_visible()
                page.locator('#split-orientation').click()
                page.wait_for_timeout(600)
                assert page.evaluate('(key) => sessionStorage.getItem(key)', saved[0]) == '{broken'
                page.get_by_role('button', name='現在の位置を保存').click()
                page.wait_for_function("""key => {
                  try { return JSON.parse(sessionStorage.getItem(key)).formatVersion===1 }
                  catch { return false }
                }""", arg=saved[0])
            finally:
                browser.close()


if __name__ == '__main__':
    main()


