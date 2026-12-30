"""Verify immediate offline write lock and revalidation on reconnect."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '*.sqlite3'))
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                context = browser.new_context()
                page = context.new_page()
                page.goto(url)
                page.locator('#spec .raw').first.wait_for(state='attached', timeout=60000)
                context.set_offline(True)
                expect(page.locator('#connection-warning')).to_be_visible()
                blocked = page.evaluate("""async()=>{
                  const {request}=await import('/services/connection.mjs')
                  try{await request('/api/v1/reviews',{method:'POST',body:'{}'});return false}
                  catch{return true}
                }""")
                assert blocked
                context.set_offline(False)
                expect(page.locator('#connection-warning')).to_be_hidden(timeout=20000)
            finally:
                browser.close()


if __name__ == '__main__':
    main()
