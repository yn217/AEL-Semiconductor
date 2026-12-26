"""Check source resume followed by an explicit line jump in a local browser."""
from urllib.parse import parse_qs, urlsplit

from browser_compare_scroll import local_server
from playwright.sync_api import sync_playwright


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.add_init_script("""window.initialSelections=[];
              window.addEventListener('sael:selection-context', e =>
                window.initialSelections.push(e.detail.primary?.id));""")
            page.goto(url + '#req=REQ-FIFO-002')
            page.locator('#selection-context').filter(has_text='REQ-FIFO-002').wait_for()
            assert page.evaluate("window.initialSelections[0]") == 'REQ-FIFO-002'
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state="attached")
            page.locator('#jump').select_option('REQ-FIFO-002')
            page.locator('#rtl .row').first.wait_for()
            page.wait_for_function("location.hash.includes('req=REQ-FIFO-002')")
            query = parse_qs(urlsplit(page.url).fragment)
            assert all(query.get(k) for k in ('project', 'profile', 'rev', 'req')), query
            artifact = page.evaluate("""async () => {
              const snap=await (await fetch('/api/snapshot')).json()
              return snap.records.find(r=>r.id==='ART-RTL')
            }""")
            assert artifact and artifact['lines'] >= 30, artifact
            page.evaluate("""({query,artifact}) => {
              const key=['sael.last-work',query.project[0],query.profile[0]].map(encodeURIComponent).join(':')
              localStorage.setItem(key,JSON.stringify({query:location.hash,panes:{rtl:{
                art:artifact.id,hash:artifact.hash,line:12,offset:40,x:0,y:0}}}))
            }""", {'query': query, 'artifact': artifact})
            page.goto(url)
            page.locator('#work-guide [data-resume]').click()
            page.locator('#rtl [data-source-line="12"]').wait_for()
            field = page.locator('#rtl .paging input')
            field.fill('25')
            field.press('Enter')
            page.locator('#rtl [data-source-line="25"]').wait_for()
            assert field.input_value() == '25', field.input_value()
            # The delayed layout-settling callback must not restore line 12
            # after the user has already navigated elsewhere.
            page.wait_for_timeout(600)
            geometry = page.locator('#rtl [data-source-line="25"]').evaluate("""row => {
              const r=row.getBoundingClientRect(), p=row.parentElement.getBoundingClientRect()
              return {top:r.top,bottom:r.bottom,paneTop:p.top,paneBottom:p.bottom}
            }""")
            assert geometry['top'] >= geometry['paneTop'] and geometry['bottom'] <= geometry['paneBottom'], geometry
            assert field.input_value() == '25', field.input_value()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
    print('Source resume and explicit jump: PASS')
