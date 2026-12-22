"""Check character-level RTL reverse lookup and keyboard line lookup."""
from urllib.parse import parse_qs, urlsplit

from browser_compare_scroll import local_server
from playwright.sync_api import sync_playwright


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state="attached")
            page.locator("#jump").select_option("REQ-FIFO-002")
            row = page.locator("#rtl .mapped").first
            row.wait_for()
            row.scroll_into_view_if_needed()
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            page.evaluate("""() => {
              const original=document.caretRangeFromPoint.bind(document)
              window.caretLookups=0
              document.caretRangeFromPoint=(...args)=>{window.caretLookups++;return original(...args)}
            }""")
            point = row.evaluate("""row => {
              const walk=document.createTreeWalker(row,NodeFilter.SHOW_TEXT)
              let node
              while(node=walk.nextNode()){
                if(row.firstChild.contains(node)||!node.textContent.trim())continue
                const offset=node.textContent.search(/\S/)
                const range=document.createRange()
                range.setStart(node,offset);range.setEnd(node,offset+1)
                const r=range.getBoundingClientRect()
                if(r.width&&r.height)return {x:r.left+r.width*.6,y:r.top+r.height*.5}
              }
              return null
            }""")
            assert point
            page.mouse.click(point["x"], point["y"])
            page.wait_for_timeout(300)
            assert page.evaluate("window.caretLookups") == 1
            pages = [u for u in requests if "/selection-page?" in u]
            if pages:  # Windowed snapshots use the server-side selection index.
                query = parse_qs(urlsplit(pages[-1]).query)
                assert int(query["endColumn"][0]) == int(query["column"][0]) + 1
            else:
                # Eager snapshots resolve locally; verify the same click
                # dispatched a character range through the view state.
                assert page.locator("#status").inner_text()
            before = len(requests)
            row.focus()
            page.keyboard.press("Enter")
            page.wait_for_timeout(200)
            assert page.evaluate("window.caretLookups") == 1
            assert not any("/selection-page?" in u for u in requests[before:])
            # Independent same-line anchors, including a supplementary Unicode
            # character and both halves of each glyph.
            result = page.evaluate("""async () => {
              const {pointerSourceRange}=await import('/features/spec-rtl/pointer-source-range.mjs')
              const {buildSpanIndexes,columnHighlights}=await import('/rendering/span-index.js')
              const row=document.createElement('div')
              Object.assign(row.style,{position:'fixed',left:'30px',top:'30px',zIndex:99999,
                font:'24px monospace',whiteSpace:'pre',background:'white',color:'black'})
              const number=document.createElement('span');number.textContent='1 '
              const text=document.createElement('span');text.textContent='ab😀cd'
              row.append(number,text);document.body.append(row)
              try{
                const records=[[1,3],[3,4],[4,6]].map(([startColumn,endColumn],i)=>({
                  id:'A'+i,kind:'Anchor',valid:true,artifact:'RTL',
                  snapshot:{span:{startLine:1,endLine:1,startColumn,endColumn}}}))
                const index=buildSpanIndexes(records).get('RTL')
                const hits=[]
                for(const [a,b] of [[0,1],[1,2],[2,4],[4,5],[5,6]]){
                  const range=document.createRange()
                  range.setStart(text.firstChild,a);range.setEnd(text.firstChild,b)
                  const box=range.getBoundingClientRect()
                  for(const fraction of [.2,.8]){
                    const p=pointerSourceRange(row,box.left+box.width*fraction,box.top+box.height/2)
                    hits.push(p?columnHighlights(index,1,p.column,p.endColumn).map(a=>a.id):[])
                  }
                }
                return hits
              }finally{row.remove()}
            }""")
            assert result == [["A0"], ["A0"], ["A0"], ["A0"], ["A1"], ["A1"],
                              ["A2"], ["A2"], ["A2"], ["A2"]], result
        finally:
            browser.close()


if __name__ == "__main__":
    main()
