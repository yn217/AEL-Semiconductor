"""A delayed RTL lexer must not block source, trace marks, or selection."""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]

def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        rtl = project / 'rtl/sync_fifo.sv'
        lines = rtl.read_text(encoding='utf8').splitlines()
        rtl.write_text(''.join(line + ' // ' + ('x' * 700) + '\n' for line in lines), encoding='utf8')
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 900})
                page.add_init_script("""(() => {
                  const NativeWorker=window.Worker, held=[]
                  window.syntaxStarted=false
                  window.releaseSyntax=()=>{window.syntaxReleased=true;for(const send of held.splice(0))try{send()}catch{}}
                  window.Worker=class extends NativeWorker {
                    postMessage(...args){
                      if(this.syntaxWorker&&!window.syntaxReleased){document.documentElement.dataset.syntaxStarted="true";held.push(()=>super.postMessage(...args))}
                      else super.postMessage(...args)
                    }
                    constructor(url,opts){super(url,opts);this.syntaxWorker=String(url).includes('sv-lex-worker')}
                  }
                })()""")
                page.on('pageerror', lambda e: print('ERROR', e))
                page.goto(url)
                page.locator('[data-syntax-started=true]').wait_for(timeout=30000)
                expect(page.locator('#rtl [data-source-line]').first).to_be_visible(timeout=30000)
                assert page.locator('#rtl [class^="sv-"]').count() == 0
                page.evaluate('() => window.releaseSyntax()')
                # Subsequent workers, if any, must also be released.
                for _ in range(10):
                    page.evaluate('() => window.releaseSyntax()')
                    if page.locator('#rtl [class^="sv-"]').count():
                        break
                    page.wait_for_timeout(200)
                try:
                    expect(page.locator('#rtl [class^="sv-"]').first).to_be_attached(timeout=5000)
                except Exception:
                    print('NOTICE', page.locator('#notice').inner_text()[:200])
                    print('HTML', page.locator('#rtl').inner_html()[:1100])
                    print('RELEASED', page.evaluate('() => [window.syntaxReleased,document.documentElement.dataset.syntaxStarted]'))
                    raise
            finally:
                browser.close()

if __name__ == '__main__':
    main()

