"""Check trace invalidation inside a wrapped Markdown source row."""
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            result = page.evaluate("""async () => {
              const {visibleSourceLines,sourceRangePoint,createTraceResolutionCache}=
                await import('/trace-edges.mjs')
              const pane=document.createElement('div'), row=document.createElement('div')
              Object.assign(pane.style,{position:'fixed',left:'20px',top:'30px',width:'160px',
                height:'70px',overflow:'auto',font:'14px/20px monospace'})
              Object.assign(row.style,{whiteSpace:'pre-wrap',overflowWrap:'anywhere'})
              row.className='raw';row.dataset.sourceLine='1'
              row.textContent='first anchor '+('wrapped specification text '.repeat(40))
              pane.append(row);document.body.append(pane)
              const span={startLine:1,startColumn:1,endLine:1,endColumn:6}
              const cache=createTraceResolutionCache()
              function sample(){
                const bounds=pane.getBoundingClientRect()
                const window=visibleSourceLines([row],bounds,undefined,true)
                return {window,visible:cache.get(JSON.stringify(window),
                  ()=>!!sourceRangePoint(row,span,bounds,'right'))}
              }
              try{
                const before=sample()
                pane.scrollTop=100
                return {before,after:sample()}
              }finally{pane.remove()}
            }""")
            assert result["before"]["visible"] is True, result
            assert result["after"]["visible"] is False, result
            assert result["before"]["window"]["first"] == result["after"]["window"]["first"], result
            assert result["before"]["window"]["last"] == result["after"]["window"]["last"], result
        finally:
            browser.close()
    print("Wrapped trace geometry: PASS")


if __name__ == "__main__":
    main()
