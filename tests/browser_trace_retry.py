"""Focused browser check for trace failure recovery controls."""
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003"]').wait_for(state="attached")
            retry = page.get_by_role("button", name="関連線を再試行")
            expect(retry).to_be_hidden()
            page.evaluate("""() => {
              window.__retried=false;
              window.addEventListener('sael:trace-retry',()=>window.__retried=true,{once:true});
              window.dispatchEvent(new CustomEvent('sael:trace-index-state',
                {detail:{pending:0,error:true,retryable:true}}));
            }""")
            expect(retry).to_be_visible()
            retry.click()
            assert page.evaluate("window.__retried")
            page.evaluate("""window.dispatchEvent(new CustomEvent('sael:trace-edges',
              {detail:{rtl:false,edges:[]}}))""")
            expect(retry).to_be_hidden()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
