from viewer_helpers import enable_follow
"""Exercise the browser on a large graph and a seekable million-line source."""
from types import SimpleNamespace
from time import perf_counter, sleep
from tempfile import TemporaryDirectory
import gzip
import json
import os
import platform
import sys
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import serve
from browse import BrowseIndex
from source_index import Source, version


def wait_for_js(page, expression, arg=None):
    # Evaluate through the browser protocol. Playwright's wait_for_function
    # polling uses eval inside the page, which the production CSP can block.
    deadline = perf_counter() + 10
    while perf_counter() < deadline:
        if page.evaluate(expression, arg):
            return
        sleep(0.02)
    raise AssertionError("Timed out waiting for browser condition: " + expression)

rows,sources=serve.snapshot()
# Combine link scale and source scale in the same browser snapshot.
large_dir=TemporaryDirectory()
large_path=Path(large_dir.name)/"million.sv"
chunk=b"// generated row\r\n"*39+b"assign wr_accept = rst_n && wr_en && !full;\r\n"
with large_path.open("wb") as stream:
    for _ in range(24999):stream.write(chunk)
    stream.write(b"// generated row\r\n"*39+b"assign wr_accept = rst_n && wr_en && !full;")
large_source=Source(large_path,version(large_path.stat()))
assert large_source.lines==1_000_000
sources["ART-RTL"]=large_source
rtl_record=next(row for row in rows if row.get("id")=="ART-RTL")
rtl_record.update(lines=large_source.lines,hash=large_source.hash)
rtl_record.pop("text",None)
for i in range(10000):
    key=f"REQ-SYN-{i:05}"
    rows.append(dict(kind="Requirement", id=key, title="Synthetic", statement="Window test",sourceAnchors=[]))
    for j in range(5):
        rows.append({"kind":"Trace","id":f"TR-{i}-{j}","from":{"id":key},
                     "to":{"id":"ART-RTL"},"relation":"implemented_by","anchors":[]})
# Concentrate links on one real requirement to exercise the expensive
# requirement-to-span reduction, in addition to the distributed 50k graph.
for i in range(5000):
    rows.append({"kind":"Trace","id":f"TR-HIGH-FANOUT-{i:05}",
                 "from":{"id":"REQ-FIFO-003-A"},"to":{"id":"ART-RTL"},
                 "relation":"implemented_by","anchors":[
                     {"anchorId":"ANC-RTL-WR-ACCEPT","role":"implementation"}]})
# Stress a single source line with many overlapping evidence spans. The viewer
# must find the line without materializing every span for every rendered row.
for i in range(5000):
    rows.append(dict(kind="Anchor",id=f"ANC-DENSE-{i:05}",artifact="ART-RTL",valid=True,
        snapshot=dict(span=dict(startLine=18,endLine=209,startColumn=1,endColumn=20))))
expected_dense_anchors=sum(1 for row in rows if row.get("kind")=="Anchor" and row.get("artifact")=="ART-RTL"
                           and row.get("valid") and row["snapshot"]["span"]["startLine"]<=26
                           and row["snapshot"]["span"]["endLine"]>=26)
# Add two distant targets. Delay their response bodies in the page, after headers.
for suffix, number in (("X",500), ("Y",900)):
    art="ART-REMOTE-"+suffix
    key="REQ-ZZZ-REMOTE-"+suffix
    anchor="REMOTE-"+suffix
    rows.extend([
        dict(id=art,kind="Artifact",artifactKind="rtl",path=suffix+".sv",lines=1000,hash="a"*64),
        dict(id=key,kind="Requirement",title="Race "+suffix,statement="synthetic",sourceAnchors=[]),
        dict(id=anchor,kind="Anchor",valid=True,artifact=art,snapshot=dict(span=dict(
            startLine=number,endLine=number,startColumn=1,endColumn=2))),
        {"kind":"Trace","id":"TR-"+suffix,"from":{"id":key},"to":{"id":art},
         "relation":"implemented_by","anchors":[dict(anchorId=anchor,role="implementation")]}])
for row in rows:
    if row["kind"]=="Trace":
        row.setdefault("reviewState","proposed")
index=BrowseIndex(rows)
revision="2"*64
payload=serve.encode(dict(records=index.catalog,page=192,windowed=True,snapshotId=revision))
full=len(serve.encode(dict(records=rows,page=192)))
window_payload=serve.encode(index.window("REQ-FIFO-003-A"))
first=len(payload)+len(window_payload)
assert first < full/3
assert not any(r["kind"]=="Trace" for r in index.catalog)
print("all vs catalog+window (bytes)",full,first)
print("first selectable payload with gzip level 1 (bytes)",
      len(gzip.compress(payload,compresslevel=1,mtime=0))+
      len(gzip.compress(window_payload,compresslevel=1,mtime=0)))

class Fixture(serve.Handler):
    def respond(self):
        if self.path!="/api/snapshot":
            return super().respond()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(payload)

class TestHTTPServer(serve.ThreadingHTTPServer):
    def __exit__(self,*args):
        self.shutdown()
        thread=getattr(self,"test_thread",None)
        if thread:thread.join()
        return super().__exit__(*args)

with sync_playwright() as pw, TestHTTPServer(("127.0.0.1",0),Fixture) as server:
    server.project=serve.PROJECT
    server.state=serve.State(server)
    server.state.versions=(SimpleNamespace(snapshot_id=revision,browse=index,sources=sources),)
    server_thread=Thread(target=server.serve_forever,daemon=True)
    server.test_thread=server_thread
    server_thread.start()
    browser=pw.chromium.launch(channel="msedge")
    page=browser.new_page()
    page.on("pageerror",lambda e:print(str(e)))
    page.set_default_timeout(9000)
    started=perf_counter()
    page.goto(f"http://127.0.0.1:{server.server_port}")
    page.wait_for_selector("#spec .raw")
    assert page.locator("#spec .raw").count() > 0, page.locator("#notice").inner_text()
    first_ms=(perf_counter()-started)*1000
    print("warm server to first selectable article (ms)", round(first_ms))
    startup=[]
    if os.environ.get("SAEL_BENCHMARK_REPORT"):
        for _ in range(30):
            started=perf_counter()
            page.reload()
            page.wait_for_selector("#spec .raw")
            startup.append((perf_counter()-started)*1000)
        startup.sort()
    page.click("#source")
    page.wait_for_selector("#spec article")
    enable_follow(page)
    for key in ("REQ-FIFO-003-A", "REQ-FIFO-003-B"):
        page.click(f"#spec [data-id={key}]")
        wait_for_js(page,"(key)=>document.querySelector('#status').textContent.startsWith(key)&&!document.querySelector('#status').textContent.includes('関連を取得中')", key)
    page.click("#spec [data-id=REQ-FIFO-003-A]")
    wait_for_js(page,"document.querySelector('#status').textContent.startsWith('REQ-FIFO-003-A')")
    assert "他 " in page.locator("#links button").first.get_attribute("title")
    samples=page.evaluate("""async()=>{
      const unchanged=document.querySelector('#rtl .row')
      const timings=[]
      for(let i=0;i<30;i++){
        await new Promise(requestAnimationFrame)
        const start=performance.now(),key='REQ-FIFO-003-'+(i%2?'A':'B')
        document.querySelector('#spec [data-id='+key+']').click()
        await new Promise((resolve,reject)=>{
          const poll=()=>{
            const status=document.querySelector('#status').textContent
            if(status.startsWith(key)&&!status.includes('関連を取得中'))resolve()
            else if(performance.now()-start>5000)reject(Error('selection timeout '+key))
            else requestAnimationFrame(poll)
          }
          requestAnimationFrame(poll)
        })
        await new Promise(requestAnimationFrame)
        const mark=document.querySelector('#rtl mark')
        if(mark)mark.getBoundingClientRect()
        timings.push(performance.now()-start)
      }
      if(unchanged&&!unchanged.isConnected)throw Error('rebuilt unchanged row')
      if(!timings.some(t=>t>0))throw Error('no selections measured')
      return timings.sort((a,b)=>a-b)
    }""")
    assert page.locator("#spec article").count()<=48
    print("selection + layout p50/p95/max ms",samples[14],samples[28],samples[-1])
    coalesced=page.evaluate("""async()=>{
      const status=document.querySelector('#status'), changes=[]
      const observer=new MutationObserver(rows=>changes.push(...rows))
      observer.observe(status,{childList:true,characterData:true,subtree:true})
      for(let i=0;i<100;i++)document.querySelector('#spec [data-id=REQ-FIFO-003-'+(i%2?'A':'B')+']').click()
      await new Promise(requestAnimationFrame)
      await new Promise(requestAnimationFrame)
      observer.disconnect()
      return {mutations:changes.length,text:status.textContent}
    }""")
    assert coalesced["mutations"]==1, coalesced
    assert coalesced["text"].startswith("REQ-FIFO-003-A"), coalesced
    print("100 synchronous selections committed once; final selection A: OK")
    seek_started=perf_counter()
    page.locator("#rtl input").fill("999809")
    page.locator("#rtl input").press("Enter")
    wait_for_js(page,"n=>[...document.querySelectorAll('#rtl .num')].some(e=>e.textContent===n)","999809")
    seek_ms=(perf_counter()-seek_started)*1000
    assert page.locator("#rtl .row").count()==192
    windows=page.evaluate("""async()=>{
      const times=[]
      for(let i=0;i<30;i++){
        const target=999000-i*19001
        const input=document.querySelector('#rtl input'),form=input.closest('form')
        const start=performance.now()
        input.value=String(target);form.requestSubmit()
        await new Promise((resolve,reject)=>{
          const poll=()=>{
            if([...document.querySelectorAll('#rtl .num')].some(e=>e.textContent===String(target)))resolve()
            else if(performance.now()-start>5000)reject(Error('source page timeout '+target))
            else requestAnimationFrame(poll)
          }
          poll()
        })
        times.push(performance.now()-start)
      }
      return times.sort((a,b)=>a-b)
    }""")
    assert windows[28]<500, windows
    print("integrated million-line RTL window p50/p95/max ms",round(windows[14],2),round(windows[28],2),round(windows[-1],2),"(initial",round(seek_ms,2),")")
    if os.environ.get("SAEL_BENCHMARK_REPORT"):
        def stats(values):
            return dict(samples=len(values),p50=round(values[(len(values)-1)//2],2),
                        p95=round(values[(95*len(values)+99)//100-1],2),maximum=round(values[-1],2))
        report=dict(platform=platform.platform(),machine=platform.machine(),
            logicalCpus=os.cpu_count(),python=platform.python_version(),
            browser=browser.version,fixture="synthetic 10k requirements / 50k links / 1M RTL lines",
            initialSingleMs=round(first_ms,2),warmNavigationMs=stats(startup),
            selectionAndLayoutMs=stats(samples),sourceWindowMs=stats(windows),
            targetsMs=dict(warmNavigation=1500,selection=150,sourceWindow=500))
        Path(os.environ["SAEL_BENCHMARK_REPORT"]).write_text(
            json.dumps(report,indent=2,ensure_ascii=False)+chr(10),encoding="utf8")
    page.locator("#rtl input").fill("26")
    page.locator("#rtl input").press("Enter")
    wait_for_js(page,"n=>[...document.querySelectorAll('#rtl .num')].some(e=>e.textContent===n)","26")
    page.locator('#rtl .row[data-line="26"]').click()
    wait_for_js(page,"n=>document.querySelector('#status').textContent.includes('アンカー 1–64 / '+n)",str(expected_dense_anchors))
    page.locator('#status [data-hit-anchor-step="1"]').click()
    wait_for_js(page,"n=>document.querySelector('#status').textContent.includes('アンカー 65–128 / '+n)",str(expected_dense_anchors))
    print("overlapping source anchors paged without full transfer:",expected_dense_anchors)
    page.evaluate("""async()=>{
      const original=window.fetch, releases={}, windows=[]
      // Windowed catalogs intentionally render only the selected remote
      // requirement. Add stable controls so this test isolates burst coalescing.
      const controls=document.createElement('div')
      controls.style='position:fixed;top:0;left:0;z-index:9999;background:white'
      for(const letter of ['X','Y']){
        const button=document.createElement('button')
        button.dataset.id='REQ-ZZZ-REMOTE-'+letter
        button.textContent=letter
        controls.append(button)
      }
      document.body.append(controls)
      window.fetch=async (url,opts)=>{
        if(url.includes('/api/browse/')&&url.includes('/window/'))windows.push(url)
        if(!url.includes('ART-REMOTE'))return original(url,opts)
        const letter=url.split('ART-REMOTE-')[1][0]
        return {ok:true,json:()=>new Promise(resolve=>{
          releases[letter]=()=>resolve(Array(192).fill(letter))
        })}
      }
      const click=letter=>controls.querySelector('[data-id=REQ-ZZZ-REMOTE-'+letter+']').click()
      const yAt900=()=>[...document.querySelectorAll('#rtl .row')].some(row=>row.querySelector('.num')?.textContent==='900'&&row.textContent.endsWith('Y'))
      const frame=()=>new Promise(requestAnimationFrame)
      for(let i=0;i<100;i++)click(i%2?'Y':'X')
      await frame()
      if(windows.length!==1||!windows[0].endsWith('REQ-ZZZ-REMOTE-Y'))throw Error('selection burst was not coalesced: '+JSON.stringify({windows,selected:document.querySelector('#jump').value,status:document.querySelector('#status').textContent,body:document.querySelector('#spec').textContent.slice(0,120)}))
      for(let i=0;i<120&&!releases.Y;i++)await frame()
      if(!releases.Y)throw Error('selected source was not requested')
      releases.Y()
      for(let i=0;i<120&&!yAt900();i++)await frame()
      if(!yAt900())throw Error('Delayed source did not render: '+JSON.stringify({rtl:document.querySelector('#rtl').textContent.slice(0,80),status:document.querySelector('#status').textContent,selected:document.querySelector('#jump').value}))
      click('X')
      for(let i=0;i<120&&!releases.X;i++)await frame()
      if(!releases.X)throw Error('first delayed source was not requested')
      click('Y')
      for(let i=0;i<120&&(!document.querySelector('#status').textContent.startsWith('REQ-ZZZ-REMOTE-Y')||!yAt900());i++)await frame()
      if(!yAt900())throw Error('current selection did not restore Y before the stale response')
      releases.X()
      await frame()
      if(!yAt900())throw Error('stale source response replaced the current selection')
      window.fetch=original
    }""")
    print("100 rapid selections coalesced; stale source response discarded: OK")
    browser.close()
large_dir.cleanup()
