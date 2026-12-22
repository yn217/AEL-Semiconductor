"""Check connector geometry on a long, horizontally scrolled syntax row."""
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            result = page.evaluate("""async () => {
              const {sourceRangePoint,invalidateSourceRange}=await import('/rendering/trace-edges.mjs')
              const pane=document.createElement('div'), row=document.createElement('div')
              Object.assign(pane.style,{position:'fixed',left:'30px',top:'40px',width:'360px',
                height:'60px',overflow:'hidden',zIndex:99999,font:'14px monospace',direction:'ltr'})
              row.className='row'
              row.dataset.sourceLine='1'
              const fragment=document.createDocumentFragment()
              for(let i=0;i<5000;i++){
                const token=document.createElement('span')
                token.textContent='wire '
                fragment.append(token)
              }
              row.append(fragment);pane.append(row);document.body.append(pane)
              pane.scrollLeft=15000
              const bounds=pane.getBoundingClientRect()
              const span={startLine:1,startColumn:1,endLine:1,endColumn:25001}
              const original=Range.prototype.getClientRects
              let calls=0
              Range.prototype.getClientRects=function(){calls++;return original.call(this)}
              try{
                const fast=sourceRangePoint(row,span,bounds,'right'), fastCalls=calls
                row.className='plain';row.style.whiteSpace='pre'
                invalidateSourceRange(row);calls=0
                const slow=sourceRangePoint(row,span,bounds,'right')
                const slowCalls=calls
                const comparisons=[]
                for(const [startColumn,endColumn] of [[1,25001],[16000,19000],[18000,18020],[1,100]]){
                  for(const side of ['left','right']){
                    const part={...span,startColumn,endColumn}
                    row.className='row';invalidateSourceRange(row)
                    const fast=sourceRangePoint(row,part,bounds,side)
                    row.className='plain';invalidateSourceRange(row)
                    const slow=sourceRangePoint(row,part,bounds,side)
                    comparisons.push(JSON.stringify(fast)===JSON.stringify(slow))
                  }
                }
                row.className='row';row.firstChild.textContent='אבג '
                invalidateSourceRange(row);calls=0
                sourceRangePoint(row,span,bounds,'right')
                return {fast,slow,fastCalls,slowCalls,bidiCalls:calls,comparisons}
              }finally{
                Range.prototype.getClientRects=original
                invalidateSourceRange(row);pane.remove()
              }
            }""")
            assert result["fast"] == result["slow"] and result["fast"] is not None, result
            assert result["fastCalls"] < 100 and result["slowCalls"] == 5000, result
            assert result["bidiCalls"] == 5000, result
            assert all(result["comparisons"]), result
        finally:
            browser.close()
    print("Horizontal trace geometry: PASS")


if __name__ == "__main__":
    main()
