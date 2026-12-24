"""Measure the real trace index in Edge with synthetic large anchors."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
from playwright.sync_api import sync_playwright
from browser_compare_scroll import local_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100000)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--order", choices=("source", "reverse", "shuffle"), default="source")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not 4096 <= args.count <= 1000000 or not 1 <= args.samples <= 30:
        parser.error("count must be 4096–1000000 and samples 1–30")
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#spec .raw, #spec .row").first.wait_for(timeout=30000)
            page.evaluate("() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
            result = page.evaluate("""async ({count,samples,order}) => {
              const {createTraceSourceIndex}=await import('/rendering/trace-edges.mjs')
              const ids=Array.from({length:count},(_,i)=>String(i))
              if(order==='reverse')ids.reverse()
              if(order==='shuffle'){
                let seed=42
                for(let i=count-1;i>0;i--){
                  seed=(Math.imul(seed,1664525)+1013904223)>>>0
                  const j=seed%(i+1);[ids[i],ids[j]]=[ids[j],ids[i]]
                }
              }
              const runs=[]
              for(let sample=0;sample<samples;sample++){
                let frames=0,ticks=0,measuring=true,reads=0,ready=0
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
                const elapsedMs=performance.now()-started
                const found=[...index(owner,'SPEC',window)].map(a=>a.id)
                const cancelled=createTraceSourceIndex(lookup,{onReady:()=>{throw Error('Stale index published')}})
                cancelled(owner,'SPEC',window);cancelled.dispose()
                measuring=false;clearInterval(heartbeat)
                if(reads!==count||ready!==1||found.length!==1||found[0]!==String(count-1))
                  throw Error('Incorrect trace index')
                runs.push({elapsedMs,frames,ticks,reads,ready})
              }
              return {count,order,visibility:document.visibilityState,runs}
            }""", dict(count=args.count, samples=args.samples, order=args.order))
            assert all(run["ticks"] > 1 for run in result["runs"]), result
            values = sorted(run["elapsedMs"] for run in result["runs"])
            result.update(browser=browser.version, platform=platform.platform(), shuffleSeed=42,
                          measuredAtUtc=datetime.now(timezone.utc).isoformat(),
                          p50Ms=values[math.ceil(len(values) * .5) - 1],
                          p95Ms=values[math.ceil(len(values) * .95) - 1], maxMs=values[-1],
                          scope="Synthetic in-browser index build; excludes HTTP and source rendering")
            output = json.dumps(result, indent=2) + "\n"
            if args.report:
                args.report.write_text(output, encoding="utf8")
            print(output, end="")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
