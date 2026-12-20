"""Exercise the real trace index module in Edge with synthetic large anchors."""
from playwright.sync_api import sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#spec .raw, #spec .row").first.wait_for(timeout=30000)
            page.evaluate("() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
            result = page.evaluate("""async () => {
              const {createTraceSourceIndex}=await import('/trace-edges.mjs')
              const count=100000, ids=Array.from({length:count},(_,i)=>String(i))
              let frames=0, ticks=0, measuring=true, reads=0, ready=0
              const heartbeat=setInterval(()=>ticks++,0)
              function tick(){if(measuring){frames++;requestAnimationFrame(tick)}}
              requestAnimationFrame(tick)
              const lookup=id=>{reads++;const line=Number(id)+1
                return {id,valid:true,artifact:'SPEC',snapshot:{span:{startLine:line,endLine:line}}}}
              let complete
              const done=new Promise(resolve=>complete=resolve)
              const index=createTraceSourceIndex(lookup,{onReady:()=>{ready++;complete()}})
              const owner={sourceAnchors:ids}, window={first:count,last:count}
              const started=performance.now()
              const initial=index(owner,'SPEC',window)
              if(initial.length||reads)throw Error('Initial lookup blocked')
              await done
              const elapsed=performance.now()-started
              const found=[...index(owner,'SPEC',window)].map(a=>a.id)
              const cancelled=createTraceSourceIndex(lookup,{onReady:()=>{throw Error('Stale index published')}})
              cancelled(owner,'SPEC',window);cancelled.dispose()
              await new Promise(resolve=>setTimeout(resolve,30))
              measuring=false;clearInterval(heartbeat)
              return {count,frames,ticks,visibility:document.visibilityState,reads,ready,found,elapsedMs:Math.round(elapsed)}
            }""")
            assert result["ticks"] > 1, result
            assert result["reads"] == result["count"] and result["ready"] == 1, result
            assert result["found"] == [str(result["count"] - 1)], result
            print(result)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
