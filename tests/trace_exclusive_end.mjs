import assert from 'node:assert/strict'
import {createTraceSourceIndex,visibleSpanElements} from '../viewer/rendering/trace-edges.mjs'

const anchor={id:'A',artifact:'RTL',valid:true,
  snapshot:{span:{startLine:10,startColumn:3,endLine:11,endColumn:1}}}
const ids=Array.from({length:300},()=>anchor.id)
const lookup=()=>anchor
const index=createTraceSourceIndex(lookup)
assert.equal([...index({sourceAnchors:ids},'RTL',{first:10,last:10})].length,300)
assert.equal([...index({sourceAnchors:ids},'RTL',{first:11,last:11})].length,0)
const target={anchor}
assert.deepEqual(index.windowTargets([target],'RTL',{first:11,last:11}),[])
const targets=Array.from({length:300},()=>target)
assert.equal([...index.windowTargets(targets,'RTL',{first:11,last:11})].length,0)
assert.equal([...index.windowTargets(targets,'RTL',{first:10,last:10})].length,300)
const rows=[10,11].map(line=>({dataset:{sourceLine:String(line)},
  getBoundingClientRect:()=>({top:line*10,bottom:line*10+10})}))
assert.deepEqual([...visibleSpanElements(rows,anchor.snapshot.span,
  {width:100,height:200,top:0,bottom:200})],[rows[0]])

let ready
const prepared=new Promise(resolve=>ready=resolve)
const asyncIndex=createTraceSourceIndex(lookup,{yieldControl:async()=>{},onReady:ready})
assert.deepEqual(asyncIndex({sourceAnchors:ids},'RTL',{first:11,last:11}),[])
await prepared
assert.equal([...asyncIndex({sourceAnchors:ids},'RTL',{first:11,last:11})].length,0)
console.log('Exclusive trace span endpoints: PASS')
