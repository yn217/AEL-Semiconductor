"""Run the isolated DEV-001 Monaco position comparison in a local browser."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import platform
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript"}

    def translate_path(self, path):
        name = urlsplit(path).path
        if name in ("/trace-edges.mjs", "/interval-window.mjs"):
            return str(ROOT.parents[2] / "viewer" / name[1:])
        return super().translate_path(path)

    def log_message(self, *_):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", help="Playwright browser channel, e.g. msedge")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(ROOT))) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, **({"channel": args.channel} if args.channel else {}))
                try:
                    page = browser.new_page()
                    origin = f"http://127.0.0.1:{server.server_port}"
                    external = []
                    def guard(route):
                        if not route.request.url.startswith(origin + "/"):
                            external.append(route.request.url)
                            route.abort()
                        else:
                            route.continue_()
                    page.route("**/*", guard)
                    page.goto(origin)
                    page.wait_for_function("window.monacoReady === true", timeout=60000)
                    result = page.evaluate("""async () => {
                      const {textSlice}=await import('/trace-edges.mjs')
                      const check=(ok,label)=>{if(!ok)throw Error(label)}
                      const toColumn=(line,col)=>Array.from(line).slice(0,col-1).join('').length+1
                      const text='信号😀A\\r\\nassign rd = 1;\\r\\n末尾'
                      const model=monaco.editor.createModel(text,'plaintext')
                      check(model.getLineCount()===3,'CRLF lines')
                      check(model.getEOL()==='\\r\\n','CRLF preserved')
                      const column=toColumn(model.getLineContent(1),4)
                      check(column===5,'code point to UTF-16')
                      const range=new monaco.Range(1,3,1,column)
                      check(model.getValueInRange(range)==='😀','exclusive range')
                      const slice=textSlice(model.getLineContent(1),0,2,3)
                      check(slice.from===2&&slice.to===column-1,'production source mapping')
                      const pos={lineNumber:2,column:8}
                      check(model.getPositionAt(model.getOffsetAt(pos)).column===8,'offset round trip')
                      const editor=monaco.editor.create(document.getElementById('editor'),
                        {model,readOnly:true,automaticLayout:false,minimap:{enabled:false}})
                      const decorations=editor.deltaDecorations([],[{range,options:{inlineClassName:'selected'}}])
                      check(decorations.length===1,'decoration')
                      editor.revealLineInCenter(2)
                      const start=performance.now()
                      const large=monaco.editor.createModel(Array.from({length:10000},(_,i)=>
                        'assign sig_'+i+' = req & !full;').join('\\n'),'plaintext')
                      const modelMs=performance.now()-start
                      check(large.getLineCount()===10000,'large model')
                      large.dispose();editor.dispose();model.dispose()
                      return {checks:8,lines:10000,modelMs}
                    }""")
                    if external:
                        raise RuntimeError(f"External requests: {external}")
                    package = json.loads((ROOT / "node_modules/monaco-editor/package.json").read_text("utf8"))
                    if package["version"] != "0.52.2" or package["license"] != "MIT":
                        raise RuntimeError("Unexpected Monaco package metadata")
                    result.update(os=platform.platform(), browser=browser.version,
                                  monaco=package["version"], license=package["license"], externalRequests=len(external))
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()
    output = json.dumps(result, indent=2) + "\n"
    print(output, end="")
    if args.report:
        args.report.write_text(output, encoding="utf8")


if __name__ == "__main__":
    main()
