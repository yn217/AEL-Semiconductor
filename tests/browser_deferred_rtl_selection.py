"""A delayed RTL lexer must not block source or requirement selection."""
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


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
            expect(page.locator('#rtl [data-source-line]').first).to_be_visible()
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            expect(page.locator('#spec mark').first).to_be_visible()
            expect(page.locator('#rtl [data-source-line]').first).to_be_visible()
            page.locator('#jump').select_option('REQ-FIFO-002')
            expect(page.locator('#spec mark').first).to_be_visible()
            page.evaluate("""() => {
              window.releaseCodeSyntaxNow=true
              for(const resolve of window.codeSyntaxWaiters||[])resolve()
            }""")
            page.locator('#rtl [class^="sv-"]').first.wait_for(state='attached', timeout=10000)
        finally:
            browser.close()


if __name__ == '__main__':
    main()
