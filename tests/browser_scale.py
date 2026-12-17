"""Opt-in Chromium benchmark. Launches a browser only when explicitly run."""
import argparse
import json
from pathlib import Path
import platform
import sys
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from workbench_scale import summarize
import serve


def run(project, samples, channel=None):
    from playwright.sync_api import sync_playwright
    if samples < 1:
        raise ValueError("samples must be positive")
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = project.resolve()
        server.state = serve.State(server)
        server.state.refresh()
        revision = server.state.versions[0].snapshot_id
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            browser = pw.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.add_init_script("""(() => {
                  window.__saelLongTasks=[]
                  try {
                    new PerformanceObserver(list=>window.__saelLongTasks.push(...list.getEntries().map(e=>e.duration)))
                      .observe({type:'longtask',buffered:true})
                  } catch {}
                })()""")
                page.goto(f"http://127.0.0.1:{server.server_port}/?metrics=1", wait_until="domcontentloaded")
                page.locator("#spec .raw").first.wait_for(timeout=120000)
                page.locator("#rtl .row").first.wait_for(timeout=120000)
                # Generated scale links are proposals. Automatic follow only
                # navigates approved links, so exercise an explicit link click.
                cdp = page.context.new_cdp_session(page)
                before = cdp.send("Runtime.getHeapUsage")
                selection = page.evaluate("""async (samples) => {
                  const select=document.querySelector('#jump')
                  const ids=[...select.options].map(o=>o.value).filter(id=>id.startsWith('REQ-SCALE-'))
                  if(ids.length<2)throw Error('Scale project needs two selectable requirements')
                  const times={spec:[],candidate:[],total:[]}
                  for(let i=0;i<samples+3;i++){
                    const id=ids[(ids.indexOf(select.value)+1)%ids.length]
                    const sample=await new Promise((resolve,reject)=>{
                      const panes=new Set(),start=performance.now()
                      let clicked=false,specMs=0,clickStart=0
                      const timeout=setTimeout(()=>{window.removeEventListener('sael:pane-rendered',on);reject(Error('Selection timeout '+id+' '+[...panes]))},60000)
                      function on(e){
                        if(e.detail.requirementId!==id||e.detail.windowMove)return
                        if(e.detail.pane==='rtl'&&!clicked)return
                        panes.add(e.detail.pane)
                        if(e.detail.pane==='spec'&&!clicked){
                          const links=document.querySelector('#links')
                          const link=links?.dataset.owner===id?links.querySelector('button[data-id]'):null
                          if(!link){
                            clearTimeout(timeout);window.removeEventListener('sael:pane-rendered',on)
                            reject(Error('No implementation link for '+id));return
                          }
                          specMs=performance.now()-start
                          clicked=true
                          clickStart=performance.now()
                          link.click()
                        }
                        if(clicked&&panes.has('spec')&&panes.has('rtl')){
                          clearTimeout(timeout);window.removeEventListener('sael:pane-rendered',on)
                          const end=performance.now()
                          resolve({spec:specMs,candidate:end-clickStart,total:end-start})
                        }
                      }
                      window.addEventListener('sael:pane-rendered',on)
                      select.value=id;select.dispatchEvent(new Event('change',{bubbles:true}))
                    })
                    if(i>=3)for(const key of Object.keys(times))times[key].push(sample[key])
                  }
                  return times
                }""", samples)
                scrolling = page.evaluate("""async (samples) => {
                  const pane=document.querySelector('#rtl'),times=[]
                  for(let i=0;i<samples;i++){
                    const ms=await new Promise((resolve,reject)=>{
                      const start=performance.now()
                      const timeout=setTimeout(()=>{window.removeEventListener('sael:pane-rendered',on);reject(Error('Scroll timeout'))},60000)
                      function on(e){
                        if(e.detail.pane!=='rtl'||!e.detail.windowMove)return
                        clearTimeout(timeout);window.removeEventListener('sael:pane-rendered',on)
                        resolve(performance.now()-start)
                      }
                      window.addEventListener('sael:pane-rendered',on)
                      pane.scrollTop=pane.scrollHeight
                    })
                    times.push(ms)
                  }
                  return times
                }""", samples)
                if errors:
                    raise RuntimeError("Browser errors: " + "; ".join(errors[:5]))
                after = cdp.send("Runtime.getHeapUsage")
                dom = cdp.send("Memory.getDOMCounters")
                long_tasks = page.evaluate("window.__saelLongTasks || []")
                return {"snapshotId": revision, "browser": browser.version, "channel": channel,
                        "os": platform.platform(), "viewport": [1920, 1080],
                        "selectionToSpecPaint": summarize(selection["spec"]),
                        "explicitCandidateToRTLPaint": summarize(selection["candidate"]),
                        "selectionAndExplicitCandidateToPaint": summarize(selection["total"]),
                        "scrollWindowToPaint": summarize(scrolling),
                        "jsHeapBefore": before, "jsHeapAfter": after, "domCounters": dom,
                        "longTasks": {"count": len(long_tasks), "maxMs": max(long_tasks, default=0)},
                        "scope": "Requirement selection plus explicit implementation link click; two animation frames after DOM commit; local HTTP included"}
            finally:
                browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--channel", help="Playwright Chromium channel, such as msedge")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = json.dumps(run(args.project, args.samples, args.channel), indent=2, ensure_ascii=False)
    if args.report:
        args.report.write_text(result + "\n", encoding="utf8")
    print(result)
