"""Exercise bounded file selection with a large synthetic source catalog."""
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.evaluate("""async () => {
              const {setupCodeViewer}=await import('/features/spec-rtl/code-viewer.mjs');
              const button=document.createElement('button');button.id='test-picker';
              document.body.append(button);
              const files=Array.from({length:10000},(_,i)=>({
                id:'RTL'+i,path:'rtl/module_'+i+'.sv',artifactKind:'rtl',hash:'hash'
              }));
              setupCodeViewer(button,{files,snapshot:{snapshotId:'test'},
                request:async()=>{throw Error('fixture has no source body')}});
            }""")
            page.locator("#test-picker").click()
            dialog = page.locator("#code-viewer")
            picker = dialog.locator("[data-cv-file]")
            assert picker.locator("option").count() <= 101
            dialog.locator("[data-cv-file-next]").click()
            expect(dialog.locator("[data-cv-file-count]")).to_contain_text("101")
            dialog.locator("[data-cv-file-query]").fill("module_9876.sv")
            expect(picker.locator("option", has_text="module_9876.sv")).to_have_count(1)
            picker.select_option("RTL9876")
            expect(picker).to_have_value("RTL9876")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
