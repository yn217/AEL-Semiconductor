"""Targeted browser regression for transient catalog worker startup failures."""
import argparse
from playwright.sync_api import sync_playwright


def check(url, channel):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
        try:
            for failures, mode in ((1, "error"), (3, "error"), (1, "message")):
                context = browser.new_context()
                context.add_init_script("""(() => {
                  const NativeWorker=window.Worker;
                  window.catalogAttempts=0;
                  window.Worker=function(url,options){
                    if(url!=='/workers/graph.js')return new NativeWorker(url,options);
                    if(++window.catalogAttempts > FAILURES)return new NativeWorker(url,options);
                    const worker=new EventTarget();
                    worker.postMessage=()=>setTimeout(()=>{
                      if(MESSAGE){
                        worker.dispatchEvent(new MessageEvent('message',{data:{error:'worker'}}));
                        return;
                      }
                      const event=new Event('error');
                      worker.dispatchEvent(event);
                      worker.onerror?.(event);
                    },0);
                    worker.terminate=()=>{};
                    return worker;
                  };
                })()""".replace("FAILURES", str(failures)).replace("MESSAGE", str(mode == "message").lower()))
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=120000)
                if failures == 1:
                    page.locator("#spec .raw, #spec .row").first.wait_for(timeout=30000)
                    assert page.evaluate("window.catalogAttempts") == 2
                else:
                    page.locator("#fresh").wait_for(timeout=30000)
                    assert page.evaluate("window.catalogAttempts") == 3
                    assert page.locator("#notice").inner_text()
                context.close()
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--channel")
    args = parser.parse_args()
    check(args.url, args.channel)
    print("Catalog worker recovery: PASS")
