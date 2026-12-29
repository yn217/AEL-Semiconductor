"""Opt-in Chromium benchmark. Launches a browser only when explicitly run."""
import argparse
import json
from pathlib import Path
import platform
import re
import subprocess
from time import monotonic
import sys
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from workbench_scale import summarize
import serve
from acceptance_audit import evidence_fingerprint
from browser_follow_oracle import follow_oracle
from performance_summary import P0_OPERATION_GOALS_MS


def probe_scale_windows(base, snapshot, samples=30):
    """Measure Core window construction and HTTP separately after browser sampling."""
    from urllib.request import urlopen
    from time import perf_counter

    result = {"firstPass": [], "reuse": []}
    for phase in result:
        for i in range(samples):
            url = f"{base}/api/browse/{snapshot}/window/REQ-SCALE-{1000+i:06d}?compact=1"
            started = perf_counter()
            with urlopen(url, timeout=120) as response:
                timing = response.headers.get("Server-Timing", "")
                response.read()
            elapsed = (perf_counter() - started) * 1000
            match = re.search(r"window-core;dur=([\d.]+)", timing)
            if not match:
                raise RuntimeError("Window Core timing missing")
            result[phase].append({"coreMs": float(match.group(1)), "httpTotalMs": elapsed,
                                  "wireCacheHit": "wire-cache-hit" in timing})
    return result


def union_ms(spans):
    total, end = 0.0, float("-inf")
    for start, stop in sorted(span for span in spans if span[1] > span[0]):
        if stop <= end:
            continue
        total += stop - max(start, end)
        end = stop
    return total


def follow_breakdown(entries, start, now):
    """Python oracle for the browser split; zero timings count as missing, as in the JS `||` fallback."""
    api = [e for e in entries if e["path"].startswith("/api/") and e["startTime"] >= start and e["responseEnd"] <= now]
    def first(*values):
        return next((v for v in values[:-1] if v), values[-1])
    wait = union_ms((first(e.get("requestStart"), e["startTime"]), first(e.get("responseStart"), e["responseEnd"])) for e in api)
    transfer = union_ms((first(e.get("responseStart"), e["responseEnd"]), e["responseEnd"]) for e in api)
    everything = union_ms((e["startTime"], e["responseEnd"]) for e in api)
    timings = [t for e in api for t in e.get("serverTiming", []) if t["name"] == "window-core"]
    cores = [t["duration"] for t in timings if t.get("description") != "wire-cache-hit"]
    return {"httpWait": wait, "httpTransfer": transfer, "render": max(0.0, now - start - everything),
            "windowCoreMs": sum(cores) if cores else None,
            "windowWireCacheHits": sum(t.get("description") == "wire-cache-hit" for t in timings)}


def window_core_summary(values):
    """Summarize samples that had a window request; samples without one are reported separately."""
    present = [v for v in values if isinstance(v, (int, float))]
    return summarize(present) if present else None


def selection_report(selection, auto_follow, warm_selection=False):
    """Mode-specific report fields; approved follow and explicit candidate clicks never share keys."""
    def measured(values):
        return summarize(values) if values and all(isinstance(v, (int, float)) for v in values) else None
    verified = bool(selection.get("domOracleVerified")) and all(selection["domOracleVerified"])
    report = {"selectionToSpecPaint": summarize(selection["spec"], correctness_verified=auto_follow and verified)}
    if auto_follow:
        report["selectionToApprovedRTLPaint"] = summarize(selection["rtl"], correctness_verified=verified)
        report["selectionToBothPanesPaint"] = summarize(selection["total"], correctness_verified=verified)
        report["domOracle"] = {"verifiedSamples": sum(selection.get("domOracleVerified", [])),
                               "scope": "Generated requirement identity and visible source ranges"}
        report["approvedFollowBreakdown"] = {
            "scope": "Approved follow only; excludes explicit candidate clicks. Wait is request-to-first-byte (Core and server handler), transfer is first-to-last byte, render is the remainder",
            "reuse": {key: summarize(selection[key]) for key in ("httpWait", "httpTransfer", "render")},
            "windowCore": window_core_summary(selection["windowCoreMs"]) if "windowCoreMs" in selection else None,
            "windowCoreMissingSamples": (sum(1 for v in selection["windowCoreMs"] if not isinstance(v, (int, float)))
                                         if "windowCoreMs" in selection else None),
            "windowWireCacheHits": selection.get("windowWireCacheHits"),
            "firstPassWindowCore": (window_core_summary(selection["firstPass"]["windowCoreMs"])
                                    if warm_selection else None),
            "firstPassWindowWireCacheHits": (selection["firstPass"].get("windowWireCacheHits")
                                             if warm_selection else None),
            "firstPass": ({key: summarize(selection["firstPass"][key]) for key in ("httpWait", "httpTransfer", "render")}
                          if warm_selection else None)}
        report["firstPass"] = ({key: measured(values) for key, values in selection["firstPass"].items()
                                if key != "domOracleVerified"}
                               if warm_selection else None)
        if warm_selection:
            report["domOracle"]["firstPassVerifiedSamples"] = sum(selection["firstPass"].get("domOracleVerified", []))
        report["windowRequestOrigins"] = {origin: selection.get("windowOrigin", []).count(origin)
            for origin in ("selection-request", "prefetch", "previous-selection", "missing")}
        report["windowOriginCore"] = window_core_summary(selection.get("windowOriginCoreMs", []))
        if warm_selection:
            goal = dict(P0_OPERATION_GOALS_MS)["select_counterpart"]
            p95 = report["selectionToApprovedRTLPaint"]["p95Ms"]
            report["revisitTargetComparison"] = dict(goalMs=goal, observedP95Ms=p95,
                withinTarget=(p95 <= goal if verified else None),
                scope="Revisit comparison only; cache residency and reference hardware are not certified")
        if warm_selection:
            report["firstPass"] = {key: value for key, value in report["firstPass"].items()
                                   if key not in ("windowOrigin", "windowOriginCoreMs")}
        report["selectionScope"] = ("First pass and revisit of the same selectable scale IDs; cache residency not guaranteed"
                                    if warm_selection else "First samples+2 selectable scale IDs, after two warmups")
    else:
        report["explicitCandidateToRTLPaint"] = summarize(selection["candidate"])
        report["selectionAndExplicitCandidateToPaint"] = summarize(selection["total"])
        report["approvedFollowBreakdown"] = None
        report["firstPass"] = None
        report["selectionScope"] = "First selectable scale IDs after three warmups"
    report["scope"] = (("Approved automatic follow" if auto_follow else "Explicit implementation link click")
                       + "; two animation frames after DOM commit; local HTTP included")
    return report


def run(project, samples, channel=None, allow_bundles=False, url=None, auto_follow=False, warm_selection=False,
        startup_samples=0, core_probe=False, selection_only=False):
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
    if samples < 1:
        raise ValueError("samples must be positive")
    if warm_selection and samples < 2:
        raise ValueError("Warm selection requires at least two distinct requirements")
    if startup_samples < 0:
        raise ValueError("startup_samples must be nonnegative")
    oracle = follow_oracle(project, samples if warm_selection else samples + 2) if auto_follow else None
    # Hash outside the timed operations. A reused server may run different code.
    source_fingerprint = evidence_fingerprint() if not url else None
    from urllib.parse import urlsplit
    http_errors = []
    class BenchmarkHandler(serve.Handler):
        def send_response(self, code, message=None):
            if code >= 400 and len(http_errors) < 100:
                http_errors.append(dict(status=code, path=urlsplit(self.path).path))
            return super().send_response(code, message)

    with serve.WorkbenchHTTPServer(("127.0.0.1", 0), BenchmarkHandler) as server, sync_playwright() as pw:
        thread = None
        if url:
            from urllib.parse import urlsplit
            from urllib.request import urlopen
            parsed = urlsplit(url)
            if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost'):
                raise ValueError('Benchmark URL must be local HTTP')
            base = f'{parsed.scheme}://{parsed.netloc}'
            with urlopen(base + '/api/snapshot', timeout=120) as response:
                revision = json.load(response)['snapshotId']
        else:
            server.project = project.resolve()
            if allow_bundles:
                from scale_workbench_server import ScaleState
                server.state = ScaleState(server)
            else:
                server.state = serve.State(server)
            server.state.refresh()
            revision = server.state.versions[0].snapshot_id
            base = f'http://127.0.0.1:{server.server_port}'
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
        try:
            startup = None
            if startup_samples:
                from browser_startup_scale import measure
                startup = measure(base, startup_samples, channel, pw)
            browser = pw.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                errors = []
                def record_http_error(response):
                    if response.status >= 400 and len(http_errors) < 100:
                        # Do not retain query strings, which may contain source text.
                        http_errors.append(dict(status=response.status, path=urlsplit(response.url).path))
                page.on("response", record_http_error)
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.add_init_script("""(() => {
                  performance.setResourceTimingBufferSize(20000)
                  window.__saelLongTasks=[]
                  try {
                    new PerformanceObserver(list=>window.__saelLongTasks.push(...list.getEntries().map(e=>e.duration)))
                      .observe({type:'longtask',buffered:true})
                  } catch {}
                })()""")
                timing_module = (ROOT / 'tests/browser_scale_window_timing.mjs').read_text(encoding='utf8')
                page.add_init_script("(() => {" + timing_module.replace('export function', 'function') +
                                     "; window.__saelWindowTiming=windowTiming})()")
                page.goto(base + '/?metrics=1', wait_until="domcontentloaded")
                try:
                    page.locator("#spec .raw").first.wait_for(timeout=120000)
                    page.locator("#rtl .row").first.wait_for(timeout=120000)
                except PlaywrightTimeoutError as error:
                    notice = page.locator("#notice").all_inner_texts()
                    raise RuntimeError(f"Viewer startup timed out; page errors={errors[:5]}; "
                                       f"HTTP errors={http_errors[:5]}; notice={str(notice)[:300]}") from error
                # A visible preview can precede the hydrated two-pane startup.
                # Measure selection after the same readiness condition as B01.
                deadline = monotonic() + 120
                while True:
                    ready_ms = page.evaluate("performance.getEntriesByName('sael-interactive-ready','mark')[0]?.startTime ?? null")
                    if ready_ms is not None:
                        break
                    if monotonic() >= deadline:
                        raise TimeoutError("Hydrated comparison did not become ready")
                    page.wait_for_timeout(50)
                # Generated scale links are proposals. Automatic follow only
                # navigates approved links, so exercise an explicit link click.
                cdp = page.context.new_cdp_session(page)
                before = cdp.send("Runtime.getHeapUsage")
                if auto_follow:
                    page.evaluate("""() => {
                      const samples=[]
                      let current=null
                      window.__saelPhaseSamples=samples
                      window.addEventListener('sael:selection-start',({detail})=>{
                        current={id:detail.id,epoch:detail.epoch,phases:{}}
                        samples.push(current)
                      })
                      window.addEventListener('sael:render-phase',({detail})=>{
                        if(!current||!Number.isFinite(detail.ms))return
                        const phase=current.phases[detail.phase]??={count:0,ms:0}
                        phase.count++;phase.ms+=detail.ms
                      })
                    }""")
                    oracle_script = (ROOT / 'tests/browser_follow_dom_oracle.js').read_text('utf8')
                    page.evaluate("() => { window.__saelDomOracle = (" + oracle_script + "); }")
                    selection = page.evaluate("""async ({samples,warm,oracle}) => {
                      const select=document.querySelector('#jump')
                  // Keep the warm-up inside the same approved sample set.
                  const ids=[...select.options].map(o=>o.value).filter(id=>id.startsWith('REQ-SCALE-')).slice(0,samples+2)
                      if(ids.length<(warm?samples:samples+2))
                        throw Error('Not enough scale requirements for the requested samples and warmups')
                      if(document.querySelector('#follow').getAttribute('aria-pressed')!=='true')
                        throw Error('Approved follow must be enabled')
                      const keys=['spec','rtl','total','httpWait','httpTransfer','render','windowCoreMs','windowWireCacheHits',
                        'windowOrigin','windowOriginCoreMs','domOracleVerified']
                      const make=()=>Object.fromEntries(keys.map(k=>[k,[]]))
                      const times=make(), first=make()
                      const union=spans=>{
                        let sum=0,end=-Infinity
                        for(const [a,b] of spans.filter(x=>x[1]>x[0]).sort((x,y)=>x[0]-y[0])){
                          if(b<=end)continue
                          sum+=b-Math.max(a,end);end=b
                        }
                        return sum
                      }
                      // Resource Timing splits Core/server wait, HTTP transfer, and the remaining render time.
                      const split=(start,now)=>{
                        const api=performance.getEntriesByType('resource').filter(e=>
                          new URL(e.name,location.href).pathname.startsWith('/api/')&&e.startTime>=start&&e.responseEnd<=now)
                        const wait=union(api.map(e=>[e.requestStart||e.startTime,e.responseStart||e.responseEnd]))
                        const transfer=union(api.map(e=>[e.responseStart||e.responseEnd,e.responseEnd]))
                        const all=union(api.map(e=>[e.startTime,e.responseEnd]))
                        const timings=api.flatMap(e=>(e.serverTiming||[]).filter(t=>t.name==='window-core'))
                        const core=timings.filter(t=>t.description!=='wire-cache-hit').map(t=>t.duration)
                        return {httpWait:wait,httpTransfer:transfer,render:Math.max(0,now-start-all),
                          windowCoreMs:core.length?core.reduce((a,b)=>a+b,0):null,
                          windowWireCacheHits:timings.filter(t=>t.description==='wire-cache-hit').length}
                      }
                      const chosen=warm?ids.slice(0,samples):ids
                      const selected=new Set()
                      const iterations=warm?chosen.length*2:samples+2
                  for(let i=0;i<iterations;i++){
                        const id=chosen[(chosen.indexOf(select.value)+1)%chosen.length]
                        const sample=await new Promise((resolve,reject)=>{
                          const start=performance.now()
                          let specMs=null,rtlMs=null,done=false,oracleFailure=null
                          const timer=setTimeout(()=>finish(Error('Follow timeout '+JSON.stringify({id,specMs,rtlMs,
                            follow:document.querySelector('#follow')?.getAttribute('aria-pressed'),
                            notice:document.querySelector('#notice')?.textContent,oracleFailure}))),15000)
                          function finish(error,paintEnd){
                            if(done)return
                            done=true;clearTimeout(timer);window.removeEventListener('sael:pane-rendered',on)
                            if(error)reject(error);else{
                              const now=paintEnd??performance.now()
                              const timing=window.__saelWindowTiming(performance.getEntriesByType('resource'),id,start,now,selected.has(id))
                              selected.add(id)
                              resolve({spec:specMs,rtl:rtlMs,total:now-start,...split(start,now),
                                windowOrigin:timing.origin,windowOriginCoreMs:timing.coreMs,domOracleVerified:true})
                            }
                          }
                          function on(e){
                            const d=e.detail
                            if(d.requirementId!==id||!d.hydrated)return
                            if(d.pane==='spec'&&!d.windowMove&&d.linked&&specMs===null)specMs=performance.now()-start
                            if(d.pane==='rtl'&&d.linked&&d.painted)rtlMs=performance.now()-start
                            if(specMs!==null&&rtlMs!==null){
                              const paintEnd=performance.now()
                              const check=window.__saelDomOracle(id,oracle[id])
                              if(check.ok)finish(null,paintEnd)
                              else{oracleFailure=check.reason;rtlMs=null}
                            }
                          }
                          window.addEventListener('sael:pane-rendered',on)
                          select.value=id;select.dispatchEvent(new Event('change',{bubbles:true}))
                        })
                    if(warm){
                      const target=i<chosen.length?first:times
                      for(const key of Object.keys(times))target[key].push(sample[key])
                    }else if(i>=2)for(const key of Object.keys(times))times[key].push(sample[key])
                      }
                      return warm?{...times,firstPass:first}:times
                    }""", {"samples": samples, "warm": warm_selection, "oracle": oracle})
                else:
                    selection = page.evaluate("""async (samples) => {
                      const select=document.querySelector('#jump')
                      const ids=[...select.options].map(o=>o.value).filter(id=>id.startsWith('REQ-SCALE-'))
                      if(ids.length<2)throw Error('Scale project needs two selectable requirements')
                      const times={spec:[],candidate:[],total:[]}
                      for(let i=0;i<samples+3;i++){
                        const id=ids[(ids.indexOf(select.value)+1)%ids.length]
                        const sample=await new Promise((resolve,reject)=>{
                          const panes=new Set(),start=performance.now()
                          let clicked=false,specMs=0,clickStart=0,linkId='',targetLine=0
                          const events=[]
                          const timeout=setTimeout(()=>{window.removeEventListener('sael:pane-rendered',on);reject(Error('Selection timeout '+JSON.stringify({id,events,linkId,clicked,
                            notice:document.querySelector('#notice')?.textContent,kind:document.querySelector('#right-kind')?.value,
                            marks:[...document.querySelectorAll('#rtl mark')].slice(0,3).map(e=>e.textContent),
                            targetLine, linked:[...document.querySelectorAll('#rtl [data-linked="1"]')].slice(0,5).map(e=>[e.dataset.sourceLine,e.getBoundingClientRect().top]),
                            pane:document.querySelector('#rtl')?.getBoundingClientRect().toJSON(),
                            rtl:document.querySelector('#rtl')?.textContent.slice(0,160),file:document.querySelector('#right-file')?.textContent,
                            links:document.querySelector('#links')?.textContent.slice(0,150)})))},15000)
                          function on(e){
                            if(e.detail.requirementId!==id||e.detail.windowMove&&e.detail.pane!=='rtl')return
                            if(e.detail.pane==='rtl'&&clicked){
                              // A scroll-driven window can supersede the original
                              // load while preserving the requested linked line.
                              const pane=document.querySelector('#rtl')
                              const row=pane.querySelector('[data-source-line="'+targetLine+'"][data-linked="1"]')
                              const p=pane.getBoundingClientRect(),r=row?.getBoundingClientRect()
                              if(!e.detail.linked||!r||r.bottom<=p.top||r.top>=p.bottom)return
                            }
                            events.push(e.detail)
                            if(e.detail.pane==='rtl'&&!clicked)return
                            panes.add(e.detail.pane)
                            if(e.detail.pane==='spec'&&!clicked){
                              if(!e.detail.hydrated)return
                              const links=document.querySelector('#links')
                              const link=links?.dataset.owner===id?links.querySelector('button[data-id]'):null
                              if(!link){
                                clearTimeout(timeout);window.removeEventListener('sael:pane-rendered',on)
                                reject(Error('No implementation link for '+id));return
                              }
                              specMs=performance.now()-start
                              clicked=true
                              linkId=link.dataset.id
                              targetLine=Number(link.textContent.match(/ L([0-9]+)/)?.[1]||0)
                              if(!targetLine){clearTimeout(timeout);window.removeEventListener('sael:pane-rendered',on);reject(Error('Missing link line'));return}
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
                pane_geometry = page.evaluate("""() => Object.fromEntries(
                  ['#rtl','#links','#workspace','#trace-dock','#work-area','body>header','#work-guide','#work-commands','body>footer'].map(s=>{const e=document.querySelector(s),r=e.getBoundingClientRect();
                    return [s,{height:r.height,clientHeight:e.clientHeight,scrollHeight:e.scrollHeight}]}))""")
                if pane_geometry['#rtl']['clientHeight'] < 100:
                    children=page.locator('#work-guide').evaluate("""e=>[...e.children].map(x=>({tag:x.tagName,
                      text:x.textContent.slice(0,35),hidden:x.hidden,height:x.getBoundingClientRect().height,
                      width:x.getBoundingClientRect().width}))""")
                    raise RuntimeError(f"RTL pane is too small: {pane_geometry}; guide={children}")
                scrolling = [] if selection_only else page.evaluate("""async (samples) => {
                  const pane=document.querySelector('#rtl'),times=[]
                  for(let i=0;i<samples;i++){
                    const ms=await new Promise((resolve,reject)=>{
                      const start=performance.now()
                      const timeout=setTimeout(()=>{window.removeEventListener('sael:pane-rendered',on);reject(Error('Scroll timeout '+i+' position='+pane.scrollTop+'/'+pane.scrollHeight+' height='+pane.clientHeight+' parent='+pane.parentElement.clientHeight))},15000)
                      function on(e){
                        if(e.detail.pane!=='rtl'||!e.detail.windowMove)return
                        clearTimeout(timeout);window.removeEventListener('sael:pane-rendered',on)
                        resolve(performance.now()-start)
                      }
                      window.addEventListener('sael:pane-rendered',on)
                      pane.scrollTop=i%2===0?pane.scrollHeight:0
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
                phase_samples = page.evaluate("window.__saelPhaseSamples || []") if auto_follow else None
                context_resources = page.evaluate("""() => performance.getEntriesByType('resource')
                  .filter(e=>new URL(e.name,location.href).pathname==='/api/v1/sv-context')
                  .slice(-500).map(e=>({durationMs:e.duration,
                    queueMs:Math.max(0,e.requestStart-e.startTime),
                    coreMs:e.serverTiming?.find(t=>t.name==='sv-context')?.duration??null}))""") if auto_follow else None
                revision_info = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                    capture_output=True, text=True, check=False)
                if source_fingerprint and evidence_fingerprint() != source_fingerprint:
                    raise RuntimeError("Source changed during benchmark; discard measurements")
                windows = probe_scale_windows(base, revision, samples) if core_probe else None
                return {"snapshotId": revision, "browser": browser.version, "channel": channel,
                        "scaleWindowProbe": windows,
                        "sourceFingerprint": source_fingerprint,
                        "sourceUnchanged": True if source_fingerprint else None,
                        "implementationBaseCommit": revision_info.stdout.strip() if revision_info.returncode == 0 else None,
                        "interactiveReadyMs": ready_ms,
                        "startupBenchmark": startup,
                        "os": platform.platform(), "viewport": [1920, 1080],
                        "httpErrors": http_errors,
                        "selectionPhaseSamples": phase_samples,
                        "lexContextResources": context_resources,
                        **selection_report(selection, auto_follow, warm_selection),
                        "scrollWindowToPaint": summarize(scrolling) if scrolling else None,
                        "rawMs": {"selection": selection, "scrollWindow": scrolling},
                        "jsHeapBefore": before, "jsHeapAfter": after, "domCounters": dom, "paneGeometry": pane_geometry,
                        "longTasks": {"count": len(long_tasks), "maxMs": max(long_tasks, default=0)}}
            finally:
                browser.close()
        finally:
            if thread:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--channel", help="Playwright Chromium channel, such as msedge")
    parser.add_argument("--allow-bundles", action="store_true", help="Read synthetic benchmark bundles")
    parser.add_argument("--auto-follow", action="store_true", help="Measure approved automatic RTL follow")
    parser.add_argument("--warm-selection", action="store_true", help="Measure first pass and revisits for approved follow")
    parser.add_argument("--startup-samples", type=int, default=0, help="Measure fresh-page startup on the indexed server")
    parser.add_argument("--core-probe", action="store_true", help="Probe generated scale window IDs from 1000 onward after browser sampling")
    parser.add_argument("--selection-only", action="store_true", help="Measure selection without scrolling the RTL pane")
    parser.add_argument("--url", help="Reuse an already indexed local benchmark server")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.warm_selection and not args.auto_follow:
        parser.error("--warm-selection requires --auto-follow")
    report = run(args.project, args.samples, args.channel, args.allow_bundles, args.url,
                 args.auto_follow, args.warm_selection, args.startup_samples, args.core_probe, args.selection_only)
    result = json.dumps(report, indent=2, ensure_ascii=False)
    if args.report:
        args.report.write_text(result + "\n", encoding="utf8")
    print(result)
    if report["startupBenchmark"] and report["startupBenchmark"]["failures"]:
        raise SystemExit(1)
