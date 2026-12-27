import assert from 'node:assert/strict'
import {clipTraceViewport} from '../viewer/rendering/trace-viewport.mjs'
import {visibleSourceLines,visibleSpanElements,createRowGeometry} from '../viewer/rendering/trace-edges.mjs'

const viewport={left:0,top:0,right:800,bottom:600}
const pane={left:-40,top:-100,right:900,bottom:750}
const clipped=clipTraceViewport(pane,viewport)
assert.deepEqual(clipped,{left:0,top:0,right:800,bottom:600,width:800,height:600})
assert.equal(clipTraceViewport({left:900,top:0,right:1000,bottom:500},viewport).width,0)
assert.equal(clipTraceViewport({left:0,top:700,right:500,bottom:800},viewport).height,0)

// Model a large mounted window whose pane extends above and below the screen.
// Only the screen intersection should be visited after the logarithmic seek.
let reads=0
const rows=Array.from({length:100000},(_,i)=>({dataset:{sourceLine:String(i+1)},
  getBoundingClientRect(){reads++;return {top:i*10-500000,bottom:i*10-499990}}}))
const measure=createRowGeometry()
assert.deepEqual(visibleSourceLines(rows,clipped,measure),{first:50001,last:50060})
const visible=[...visibleSpanElements(rows,{startLine:1,endLine:100000,endColumn:2},clipped,measure)]
assert.equal(visible.length,60)
assert.equal(visible[0].dataset.sourceLine,'50001')
assert.ok(reads<100,`Geometry reads: ${reads}`)
console.log(`Trace viewport: PASS (100000 rows, ${reads} geometry reads)`)
