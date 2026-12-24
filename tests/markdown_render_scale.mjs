import {performance} from 'node:perf_hooks'
import {markdownLine,createMarkdownRenderCache} from '../viewer/rendering/markdown-line.js'
import {buildHighlightIndex,visibleHighlights,highlightLinesInWindow} from '../viewer/rendering/span-index.js'
import {changedHighlightRows} from '../viewer/features/spec-rtl/source-window.mjs'
import assert from 'node:assert/strict'

// CPU-only repeated source windows. DOM layout and HTTP are excluded.
const rows=Array.from({length:192},(_,i)=>i%3===0?'| Signal | '+i+' | **条件** |':
  i%3===1?'## 要求 '+i:'FIFO の読み出し条件を確認する。')
const cache=createMarkdownRenderCache()
function render(useCache){
  let size=0
  for(let i=0;i<rows.length;i++){
    const key=JSON.stringify(['ART',i,rows[i]])
    let result=useCache?cache.get(key):null
    if(!result){result=markdownLine(rows[i]);if(useCache)cache.set(key,result)}
    size+=result.html.length
  }
  return size
}
const expected=render(false)
assert.equal(render(true),expected)
const anchor=(line)=>({snapshot:{span:{startLine:line,startColumn:1,endLine:line,endColumn:3}}})
const before=buildHighlightIndex('A',[anchor(20)]),after=buildHighlightIndex('A',[anchor(130)])
function paint(sparse){
  let candidates
  if(sparse){
    candidates=highlightLinesInWindow(before,1,rows.length)
    for(const line of highlightLinesInWindow(after,1,rows.length))candidates.add(line)
  }
  return changedHighlightRows(before,after,1,rows,null,visibleHighlights,candidates)
}
assert.deepEqual([...paint(true)].sort(),[...paint(false)].sort())
function measure(fn){
  const samples=[]
  for(let run=0;run<5;run++){
    const start=performance.now()
    for(let i=0;i<200;i++)fn()
    samples.push(performance.now()-start)
  }
  return samples
}
console.log(JSON.stringify({scope:'CPU only, 200 windows per sample',markdown:measure(()=>render(false)),
  cachedMarkdown:measure(()=>render(true)),fullPaint:measure(()=>paint(false)),sparsePaint:measure(()=>paint(true))},null,2))
