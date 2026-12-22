import assert from 'node:assert/strict'
import {anchorScrollDelta,setupAnchorScrollSync,selectedScrollAnchor,createScrollAnchorResolver} from '../viewer/anchor-scroll-sync.mjs'

assert.equal(anchorScrollDelta(30,50,10,10),20)
assert.equal(anchorScrollDelta(30,50,10,20),10)
globalThis.CSS={escape:value=>value}
let frame
globalThis.requestAnimationFrame=callback=>{frame=callback;return 1}
function pane(top,anchorTop){
  const events={}
  const result={scrollTop:0,scrollHeight:1000,clientHeight:200,firstElementChild:null,
    addEventListener:(name,callback)=>events[name]=callback,
    getBoundingClientRect:()=>({top}),
    querySelector:()=>({getClientRects:()=>[{}],getBoundingClientRect:()=>({top:top+anchorTop-result.scrollTop})}),
    scroll:()=>events.scroll()}
  return result
}
const left=pane(0,50),right=pane(0,90)
const button={setAttribute(name,value){this[name]=value}}
const sync=setupAnchorScrollSync(button,[left,right])
const anchor=id=>({id,valid:true,artifact:id,snapshot:{span:{startLine:1}}})
const first=anchor('FIRST'), second=anchor('SECOND'), explicit={...second,id:'SECOND-2'}
assert.equal(selectedScrollAnchor([first,second],'SECOND'),second)
assert.equal(selectedScrollAnchor([first,second],'SECOND',explicit),explicit)
assert.equal(selectedScrollAnchor([first,second],'OTHER',explicit),null)
assert.equal(selectedScrollAnchor([{...first,valid:false},second]),second)
const many=Array.from({length:12000},(_,i)=>anchor('FILE-'+Math.floor(i/2)))
let reads=0
const tracked=new Proxy(many,{get(target,key,receiver){
  if(typeof key==='string'&&/^\d+$/.test(key))reads++
  return Reflect.get(target,key,receiver)
}})
assert.equal(selectedScrollAnchor(tracked,'FILE-2000'),many[4000])
const scanned=reads
assert.equal(selectedScrollAnchor(tracked,'FILE-100'),many[200])
assert.equal(reads,scanned,'previously scanned files use the index')
assert.equal(selectedScrollAnchor(tracked,'FILE-5000'),many[10000])
assert.equal(selectedScrollAnchor(tracked,'FILE-4500'),many[9000],
  'files beyond the index budget retain first-match semantics')
assert.equal(selectedScrollAnchor(tracked,'MISSING'),null)
let ready, yields=0
const resolve= createScrollAnchorResolver({yieldControl:async()=>{yields++},onReady:()=>ready?.()})
function nextReady(){return new Promise(done=>{ready=done})}
let settled=nextReady()
assert.equal(resolve(many,'FILE-5000'),null,'large lookups do not block painting')
await settled
assert.ok(yields>=2)
settled=nextReady()
assert.equal(resolve(many,'FILE-5000'),null,'overflow lookup is also cooperative')
await settled
assert.equal(resolve(many,'FILE-5000'),many[10000])
assert.equal(resolve(many,'FILE-100'),many[200])
assert.equal(resolve(many,'FILE-5000',many[10001]),many[10001])
sync.setPair(anchor('LEFT'),anchor('RIGHT'))
button.onclick()
assert.equal(right.scrollTop,40)
right.scroll() // Ignore the programmatic scroll.
left.scrollTop=15
left.scroll()
frame()
assert.equal(right.scrollTop,55)
right.scroll()
sync.setPair(null,null)
assert.equal(button.disabled,true)
assert.equal(button['aria-pressed'],'false')
console.log('Anchor scroll synchronization passed')
