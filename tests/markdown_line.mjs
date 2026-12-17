import {markdownLine,markdownFenceRows,markdownTableRows,diagramReference} from '../viewer/markdown-line.js'
function check(ok,message){if(!ok)throw Error(message)}
const heading=markdownLine('### 要求 **受付**',[[7,9]])
check(heading.className.includes('md-h3')&&heading.html.includes('<strong>'),'heading')
check(heading.html.includes('<mark>'),'heading highlight')
const table=markdownLine('| `a|b` | 信号 |',[[10,12]])
check(table.columns===2&&table.html.includes('<code>')&&table.html.includes('a|b'),'table code pipe')
check(!table.html.includes('style='),'table rendering works under the strict CSP')
const cellSource='| 甲😀 | `a|b` |'
const cellMarkup=markdownLine(cellSource,[],false,null,true).html
check(cellMarkup.includes('data-cell-start="2" data-cell-end="4"'),'Unicode cell coordinates')
check(!markdownLine('| --- | --- |',[],false,null,true).html.includes('data-cell-start'),'divider not selectable')
check(markdownLine('| --- | :---: |').className.includes('md-divider'),'divider')
const rows=['信号 | 意味','--- | :---:','`a|b` | 値','通常文','x | y']
const tableRows=markdownTableRows(rows,20)
check([...tableRows].join(',')==='20,21,22','unbounded pipe table detection')
check(markdownLine(rows[1],[],false,null,true).className.includes('md-divider'),'unbounded divider')
const mappedTable=markdownLine(rows[2],[[1,4]],false,null,true)
check(mappedTable.columns===2&&mappedTable.html.includes('<mark>')&&mappedTable.html.includes('a|b'),'table source mapping')
check(markdownTableRows(['next | row','plain'],23,new Set(),tableRows).has(23),'window continuation')
check(markdownTableRows(rows,20,new Set([20,21,22])).size===0,'fenced table ignored')
check(!markdownLine('<img src=x onerror=alert(1)>').html.includes('<img'),'HTML escaping')
const fenced=markdownFenceRows(['# code','| x |','```','# heading'],300,['`',3])
check(fenced.has(300)&&fenced.has(302)&&!fenced.has(303),'fence continuation')
check(!markdownLine('# code',[],true).className.includes('heading'),'fenced heading')
const diagrams=new Map([['specs/fifo.svg',{id:'ART-FIFO',artifactKind:'diagram'}]])
const resolve=target=>diagramReference('specs/fifo.md',target,diagrams)
check(resolve('./fifo.svg')==='ART-FIFO','registered relative diagram')
check(resolve('../specs/fifo.svg')==='ART-FIFO','normalized relative diagram')
for(const path of ['../../specs/fifo.svg','https://example.com/fifo.svg','/specs/fifo.svg',
  'fifo.svg?x','..\\fifo.svg','missing.svg'])check(!resolve(path),'reject '+path)
const image=markdownLine('![回路](fifo.svg)',[[2,4]],false,resolve)
check(image.html.includes('data-diagram-open="ART-FIFO"')&&image.html.includes('<mark>'),'diagram source mapping')
check(!markdownLine('![外部](https://example.com/x.svg)',[],false,resolve).html.includes('<button'),'no external image')
check(!markdownLine('![回路](fifo.svg)',[],true,resolve).html.includes('<button'),'fenced image')
const overlap=markdownLine('甲😀乙丙',Array.from({length:50000},(_,i)=>i%2?[1,3]:[2,4]))
check((overlap.html.match(/<mark>/g)||[]).length===1&&overlap.html.includes('😀乙丙'),
  'overlapping Unicode ranges are merged')
const separated=markdownLine('a **bc** d',[[0,1],[4,5],[5,6],[9,10]])
check(separated.html.includes('<strong>')&&(separated.html.match(/<mark>/g)||[]).length===3,
  'merged ranges preserve inline formatting')
console.log('Markdown source rendering: PASS')
