"""Opt-in local Chromium benchmark of real source panes on a generated project."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from generate_scale_project import generate
from scale_workbench_server import ReadOnlyHandler, ScaleState


def summary(values):
    values = sorted(values)
    if not values:
        return None
    def percentile(p):
        return values[max(0, math.ceil(len(values) * p) - 1)]
    return {"n": len(values), "p50Ms": percentile(.5), "p95Ms": percentile(.95),
            "p99Ms": percentile(.99), "maxMs": values[-1]}


OPERATION = """async ({kind,line,id,paneId}) => {
  const pane=document.querySelector('#'+paneId), select=document.querySelector('#jump')
  const start=performance.now()
  return await new Promise((resolve,reject)=>{
    let finished=false
    const timeout=setTimeout(()=>finish(Error('Timeout '+kind)),20000)
    function finish(error){
      if(finished)return
      finished=true;clearTimeout(timeout);window.removeEventListener('sael:pane-rendered',on)
      if(error)reject(error)
      else requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(performance.now()-start)))
    }
    function on({detail}){
      if(detail.pane!==paneId)return
      if(kind==='scroll'&&!detail.windowMove)return
      if(kind==='select'&&(detail.requirementId!==id||!detail.hydrated))return
      if(kind==='jump'){
        const row=pane.querySelector('[data-source-line="'+line+'"]')
        if(!row)return
        const r=row.getBoundingClientRect(),p=pane.getBoundingClientRect()
        if(r.bottom<=p.top||r.top>=p.bottom)return
      }
      finish()
    }
    window.addEventListener('sael:pane-rendered',on)
    if(kind==='scroll')pane.scrollTop=pane.scrollTop>pane.scrollHeight/2?0:pane.scrollHeight
    else if(kind==='select'){
      select.value=id;select.dispatchEvent(new Event('change',{bubbles:true}))
    }else{
      const form=pane.querySelector('.paging')
      if(!form){finish(Error('Paging unavailable'));return}
      form.querySelector('input[type=number]').value=line
      form.requestSubmit()
    }
  })
}"""


def measure(project, args):
    from playwright.sync_api import sync_playwright
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), ReadOnlyHandler) as server:
        server.project, server.profile, server.report_path = project, None, None
        server.state = ScaleState(server)
        server.state.refresh()
        snapshot = server.state.versions[0].snapshot_id
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, **({"channel": args.channel} if args.channel else {}))
                try:
                    context = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
                    ready, failures = [], []
                    page = None
                    for sample in range(args.samples):
                        if page:
                            page.close()
                        page = context.new_page()
                        page.add_init_script("""window.__longTasks=[];
                          try{new PerformanceObserver(l=>window.__longTasks.push(...l.getEntries().map(e=>e.duration)))
                            .observe({type:'longtask',buffered:true})}catch{}""")
                        try:
                            page.goto(f"http://127.0.0.1:{server.server_port}/?metrics=1", wait_until="domcontentloaded", timeout=120000)
                            deadline = monotonic() + 120
                            while True:
                                mark = page.evaluate("performance.getEntriesByName('sael-interactive-ready','mark')[0]?.startTime ?? null")
                                if mark is not None:
                                    ready.append(mark)
                                    break
                                if monotonic() >= deadline:
                                    raise TimeoutError("Interactive readiness mark not observed")
                                page.wait_for_timeout(50)
                        except Exception as error:
                            failures.append({"kind": "startup", "sample": sample, "errorType": type(error).__name__,
                                             "reason": str(error)[:500]})
                    if not ready:
                        raise RuntimeError("No successful startup samples: " + str(failures))
                    # Use a fresh hydrated page if the last startup failed.
                    if failures:
                        return {"snapshotId": snapshot, "startup": summary(ready), "failures": failures}
                    cdp = context.new_cdp_session(page)
                    heap_before = cdp.send("Runtime.getHeapUsage")
                    ids = page.locator("#jump option").evaluate_all(
                        "options=>options.map(o=>o.value).filter(v=>v.startsWith('REQ-SCALE-'))")
                    if len(ids) < 2:
                        raise ValueError("At least two scale requirements are required")
                    last = {pane: int(page.locator(f"#{pane} .paging input[type=number]").get_attribute("max"))
                            for pane in ("rtl", "spec")}
                    raw = {"select": [], "rtlScroll": [], "rtlJump": [], "specScroll": [], "specJump": []}
                    diagnostics = []
                    for i in range(args.samples):
                        for operation in raw:
                            pane = "spec" if operation.startswith("spec") else "rtl"
                            kind = "select" if operation == "select" else "scroll" if operation.endswith("Scroll") else "jump"
                            params = {"kind": kind, "paneId": pane, "id": ids[(i + 1) % len(ids)],
                                      "line": max(1, last[pane] - 100 - i * 137) if i % 2 == 0 else 1 + i}
                            try:
                                if args.diagnostic and operation == "rtlJump":
                                    page.evaluate("""() => {
                                      performance.clearResourceTimings()
                                      window.__benchPhases=[]
                                      window.__benchListener=e=>window.__benchPhases.push(e.detail)
                                      window.addEventListener('sael:render-phase',window.__benchListener)
                                    }""")
                                raw[operation].append(page.evaluate(OPERATION, params))
                                if args.diagnostic and operation == "rtlJump":
                                    diagnostics.append(page.evaluate("""() => {
                                      window.removeEventListener('sael:render-phase',window.__benchListener)
                                      return {phases:window.__benchPhases,resources:performance.getEntriesByType('resource')
                                        .filter(e=>new URL(e.name).pathname.startsWith('/api/'))
                                        .map(e=>({route:new URL(e.name).pathname.replace(/[A-Z0-9_-]{8,}/g,':id'),
                                          durationMs:e.duration,waitMs:e.responseStart-e.requestStart,
                                          serverTiming:e.serverTiming.map(t=>({name:t.name,ms:t.duration}))}))}
                                    }"""))
                            except Exception as error:
                                failures.append({"kind": operation, "sample": i, "errorType": type(error).__name__})
                    heap_after = cdp.send("Runtime.getHeapUsage")
                    dom = cdp.send("Memory.getDOMCounters")
                    tasks = page.evaluate("window.__longTasks||[]")
                    resources = page.evaluate("""() => performance.getEntriesByType('resource')
                      .filter(e=>new URL(e.name).pathname.startsWith('/api/'))
                      .reduce((a,e)=>({requests:a.requests+1,transferBytes:a.transferBytes+(e.transferSize||0)}),
                        {requests:0,transferBytes:0})""")
                    return {"snapshotId": snapshot, "browser": browser.version, "channel": args.channel,
                            "os": platform.platform(), "viewport": [1920, 1080], "sourceLines": last,
                            "measuredAtUtc": datetime.now(timezone.utc).isoformat(),
                            "scope": "Local indexed server, fresh pages in one browser context; startup to interactive mark; operations to pane event plus two frames. No OS cold-cache guarantee.",
                            "startup": summary(ready), "operations": {k: summary(v) for k, v in raw.items()},
                            "rawMs": {"startup": ready, **raw}, "failures": failures,
                            "heapBefore": heap_before, "heapAfter": heap_after, "dom": dom,
                            "longTasks": {"count": len(tasks), "maxMs": max(tasks, default=0)},
                            "apiResourcesOnFinalPage": resources,
                            **({"rtlJumpDiagnostics": diagnostics} if args.diagnostic else {})}
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl-lines", type=int, default=1_000_000)
    parser.add_argument("--spec-lines", type=int, default=100_000)
    parser.add_argument("--requirements", type=int, default=1000)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--channel", default="msedge")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--diagnostic", action="store_true", help="Record API and render phase timings for RTL jumps")
    args = parser.parse_args()
    if args.samples < 1 or args.requirements < 2 or args.spec_lines < args.requirements or args.rtl_lines < args.requirements * 5 + 2:
        parser.error("Invalid fixture dimensions or sample count")
    with TemporaryDirectory(prefix="sael-large-browser-") as tmp:
        project = generate(Path(tmp) / "project", requirements=args.requirements, rtl_lines=args.rtl_lines,
                           bundle_size=256, realistic=True, spec_lines_count=args.spec_lines)
        report = measure(project, args)
    report["fixture"] = {"rtlLines": args.rtl_lines, "specLines": args.spec_lines,
                         "requirements": args.requirements, "seed": 42}
    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.write_text(output, encoding="utf8")
    print(output, end="")
    raise SystemExit(bool(report["failures"]))


if __name__ == "__main__":
    main()
