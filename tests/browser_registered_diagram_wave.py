from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from functools import partial
from browser_waveform_seek import Handler
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]

def main():
    with ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'viewer'))) as server:
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='msedge',headless=True)
                try:
                    page=browser.new_page()
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.evaluate('''async () => {
                      const {mountRegisteredDiagram}=await import('/features/waveform/registered-diagram.mjs')
                      document.body.replaceChildren()
                      const host=document.createElement('section');document.body.append(host)
                      const snapshot={snapshotId:'a'.repeat(64),profileId:'default',records:[
                        {id:'RTL',kind:'Artifact',artifactKind:'rtl',path:'rtl.sv',hash:'b'.repeat(64)},
                        {id:'VCD',kind:'Artifact',path:'run.vcd'}]}
                      const anchor={artifactId:'RTL',span:{startLine:1,startColumn:1,endLine:1,endColumn:20}}
                      const request=async url=>{
                        let data
                        if(url.includes('/diagram/'))data=url.includes('element=')?
                          {items:[{anchors:[anchor],requirementIds:[]}]}:
                          {snapshotId:snapshot.snapshotId,profileId:'default',mapped:['gate'],
                            svg:'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect id="gate" width="40" height="40"/></svg>'}
                        else if(url.includes('source-range-batch'))data={snapshotId:snapshot.snapshotId,
                          items:[{index:0,status:'ok',text:'assign ready = 1;'}]}
                        else if(url.includes('waveform/'))data={state:'ready',signals:[{id:1,name:'top.ready',width:1}]}
                        else throw Error(url)
                        return {ok:true,json:async()=>data}
                      }
                      mountRegisteredDiagram(host,{request,context:()=>snapshot,openSource:()=>{},
                        openWaveSignal:args=>{window.opened=args}})
                    }''')
                    page.get_by_label('登録図 ID').fill('DIAGRAM')
                    page.get_by_role('button',name='登録図を表示').click()
                    page.locator('svg #gate').click()
                    page.get_by_role('button',name='候補を検索').click()
                    page.get_by_role('button',name='top.ready [1] → 波形を開く').click()
                    assert page.evaluate('window.opened.signalId')==1
                    assert page.evaluate('window.opened.returnToDiagram()') is True
                finally:
                    browser.close()
        finally:
            server.shutdown();thread.join()

if __name__=='__main__':
    main()
