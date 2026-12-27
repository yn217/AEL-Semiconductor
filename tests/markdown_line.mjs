import assert from 'node:assert/strict'
import {markdownLine,markdownFenceRows,markdownTableRows,diagramReference,projectReference,createMarkdownRenderCache,markdownRenderKey,tableCells} from '../viewer/rendering/markdown-line.js'

for(const text of ['| a | b |',' a | b ','| 日本語 | 値 |',' | | ','a|b|c','|']){
  const chars=Array.from(text), pipes=[]
  for(let i=0;i<chars.length;i++)if(chars[i]==='|')pipes.push(i)
  const start=chars.slice(0,pipes[0]).every(c=>/\s/.test(c))?pipes[0]:-1
  const end=chars.slice(pipes.at(-1)+1).every(c=>/\s/.test(c))?pipes.at(-1):chars.length
  const bounds=[start,...pipes.filter(p=>p>start&&p<end),end]
  assert.deepEqual(tableCells(text),bounds.slice(0,-1).map((a,i)=>[a+1,bounds[i+1]]))
}
assert.deepEqual(tableCells('|'.repeat(10000)),[])
assert.deepEqual(tableCells('`x`'+'|'.repeat(10000)),[])
assert.ok(markdownLine('*'+'a'.repeat(4096)).html.includes('*'+'a'.repeat(4096)))

// Repeated generated rows share the rendered HTML only in the same context.
{
  const cache=createMarkdownRenderCache(), text='| **signal** | value |'
  let renders=0
  function render(snapshot,path,table){
    const key=markdownRenderKey(snapshot,'SPEC',path,text,false,table,null)
    let result=cache.get(key)
    if(!result){renders++;result=markdownLine(text,[],false,null,table);cache.set(key,result)}
    return result
  }
  for(let i=0;i<1000;i++)render('v1','spec/a.md',true)
  assert.equal(renders,1)
  render('v2','spec/a.md',true);render('v1','spec/b.md',true);render('v1','spec/a.md',false)
  assert.equal(renders,4)
}
{
  const row='| 😀 ``a`|b`` | `unclosed | 最後 |', chars=Array.from(row)
  const cells=tableCells(row).map(([a,b])=>chars.slice(a,b).join('').trim())
  if(JSON.stringify(cells)!==JSON.stringify(['😀 ``a`|b``','`unclosed','最後']))throw Error('code runs in table')
  const rendered=markdownLine(row,[],false,null,true)
  if(rendered.columns!==3||!rendered.html.includes('<code>')||!rendered.html.includes('a`|b'))throw Error('code run rendering')
}
{
  const fence=String.fromCharCode(96).repeat(3)
  const rows=['<!-- start',fence,'end -->本文',fence,'<!-- code -->',fence,'<!-- hidden -->']
  const result=markdownFenceRows(rows,1)
  if([...result].join(',')!=='4,5,6'||result.comments.get(3)!==7||result.comments.get(7)!==15)
    throw Error('Markdown block comments and fences')
  const html=markdownLine(rows[2],[],false,null,false,null,result.comments.get(3)).html
  if(html.includes('-->')||!html.includes('data-source-start="7"')||!html.includes('本文'))
    throw Error('Comment suffix source mapping')
  const resumed=markdownFenceRows(['end -->tail'],20,{fence:null,comment:true})
  if(resumed.comments.get(20)!==7)throw Error('Resumed comment context')
  const clipped=markdownFenceRows(['<!-- clipped','visible'],1,null,new Set([1]))
  if(clipped.comments.has(2))throw Error('Truncated line must not hide later source')
}
function check(ok,message){if(!ok)throw Error(message)}
for(const text of ['', '通常の仕様 😀 & <信号>', '  plain text', '123 value', 'a > b',
  '## 見出し', '- item', '1. item', '| a | b |', '**strong**', '`signal`']){
  const fast=markdownLine(text), full=markdownLine(text,[[0,0]])
  check(JSON.stringify(fast)===JSON.stringify(full),'plain path parity: '+text)
}
const cache=createMarkdownRenderCache({maxEntries:2,maxChars:6})
cache.set('a',{html:'aaa'});cache.set('b',{html:'bb'});cache.get('a')
cache.set('c',{html:'ccc'})
check(!cache.get('b')&&cache.get('a')&&cache.get('c'),'bounded Markdown cache uses LRU')
cache.set('large',{html:'1234567'})
check(!cache.get('large')&&cache.get('a'),'oversized Markdown does not evict cache')
cache.set('a',{html:'x'});cache.set('d',{html:'yy'})
check(cache.get('a')?.html==='x'&&!cache.get('c'),'cache replacement tracks size')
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
const boundary=markdownTableRows(['plain','信号 | 意味'],40,new Set(),new Set(),'--- | :---:')
check(boundary.has(41)&&!boundary.has(40),'header at window boundary')
check(markdownTableRows(['--- | :---:','値 | 値'],42,new Set(),boundary).has(43),'boundary continuation')
check(!markdownTableRows(['信号 | 意味'],41,new Set([41]),new Set(),'--- | ---').has(41),'fenced boundary ignored')
check(!markdownTableRows(['信号 | 意味'],41,new Set(),new Set(),'--- | 値').has(41),'invalid boundary delimiter')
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
const list=markdownLine('   - **信号😀** と *条件*',[[9,10]])
check(list.className.includes('md-list')&&list.className.includes('md-indent-1')&&
  list.html.includes('<strong>')&&list.html.includes('<em>'),'list and emphasis')
check(markdownLine('12. 順序').className.includes('md-list'),'ordered list')
check(markdownLine('> 注意').className==='md-quote','blockquote')
check(markdownLine('signal_name_value').html.includes('signal_name_value')&&
  !markdownLine('signal_name_value').html.includes('<em>'),'identifier remains literal')
check(!markdownLine('\\*literal\\*').html.includes('<em>'),'escaped emphasis')
check(!markdownLine('_a '.repeat(1000)).html.includes('<em>'),'unclosed emphasis remains literal')
const artifacts=new Map([['rtl/fifo.sv',{id:'ART-RTL',artifactKind:'rtl',path:'rtl/fifo.sv'}]])
const resolveFile=target=>projectReference('specs/fifo.md',target,artifacts)?.id
check(resolveFile('../rtl/fifo.sv')==='ART-RTL','registered source reference')
for(const target of ['../../rtl/fifo.sv','https://example.com','../rtl/fifo.sv#L2',
  '..\\rtl\\fifo.sv','../rtl/%66ifo.sv','/rtl/fifo.sv'])check(!resolveFile(target),'reject source link '+target)
const linked=markdownLine('参照 [信号😀](../rtl/fifo.sv)',[[5,7]],false,null,false,resolveFile).html
check(linked.includes('data-artifact-open="ART-RTL"')&&linked.includes('<mark>')&&
  linked.includes('data-source-start="4"'),'source link preserves Unicode coordinates')
check(!markdownLine('[外部](https://example.com)',[],false,null,false,resolveFile).html.includes('<button'),
  'external link stays inert')
check(!markdownLine('`[RTL](../rtl/fifo.sv)`',[],false,null,false,resolveFile).html.includes('<button'),
  'code link stays literal')
const brackets='['.repeat(4000)
const bracketLine=markdownLine(brackets+' [信号😀](../rtl/fifo.sv)',[],false,null,false,resolveFile)
check((bracketLine.html.match(/data-artifact-open=/g)||[]).length===1&&
  bracketLine.html.includes('data-source-start="4001"'),'long unmatched bracket prefix')
for(const text of ['[a](bad path)','[a](nested(path))','[a](','[](/x)']){
  check(!markdownLine(text,[],false,null,false,()=> 'ART-RTL').html.includes('<button'),
    'invalid link stays literal')
}
console.log('Markdown source rendering: PASS')
