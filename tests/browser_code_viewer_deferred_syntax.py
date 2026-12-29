"""Verify delayed syntax decoration preserves code selection and DOM identity."""
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server
from pathlib import Path
import os


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            def delay_syntax(route):
                response = route.fetch()
                source = response.text().replace('export function prepareSvAnalysis(', 'function prepareSvAnalysisOriginal(')
                source += """
                export async function prepareSvAnalysis(...args){
                  const result=await prepareSvAnalysisOriginal(...args)
                  await new Promise(resolve=>{
                    if(window.releaseCodeSyntaxNow)resolve()
                    else (window.codeSyntaxWaiters??=[]).push(resolve)
                  })
                  return result
                }
                """
                route.fulfill(response=response, body=source)
            page.route('**/sv-lex-jobs.mjs', delay_syntax)
            page.goto(url, wait_until='domcontentloaded')
            page.locator('details:has(button:text-is("Code Viewer")) > summary').click()
            page.get_by_role('button', name='Code Viewer', exact=True).click()
            dialog = page.locator('#code-viewer')
            dialog.locator('[data-cv-file]').select_option('ART-RTL')
            expect(dialog.locator('[data-code]').first).to_be_visible()
            page.evaluate("""() => {
              const code=document.querySelector('#code-viewer [data-code]')
              window.originalCode=code
              const range=document.createRange();range.selectNodeContents(code)
              const sel=window.getSelection();sel.removeAllRanges();sel.addRange(range)
              window.selectedText=sel.toString()
              window.releaseCodeSyntaxNow=true
              for(const resolve of window.codeSyntaxWaiters||[])resolve()
            }""")
            expect(dialog).to_have_attribute('data-cv-syntax', 'pending')
            assert page.evaluate('() => window.getSelection().toString()===window.selectedText')
            page.evaluate('() => window.getSelection().removeAllRanges()')
            expect(dialog).to_have_attribute('data-cv-syntax', 'ready')
            assert page.evaluate("() => window.originalCode===document.querySelector('#code-viewer [data-code]')")
            assert dialog.locator('[data-code] [class^="sv-"]').count() > 0
            if output := os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(output)
                directory.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(directory / 'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory / 'light.png'))
        finally:
            browser.close()


if __name__ == '__main__':
    main()
