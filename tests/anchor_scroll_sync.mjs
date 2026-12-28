import assert from 'node:assert/strict'
import {anchorScrollDelta,setupAnchorScrollSync,selectedScrollAnchor,createScrollAnchorResolver} from '../viewer/rendering/anchor-scroll-sync.mjs'

assert.equal(anchorScrollDelta(30,50,10,10),20)
assert.equal(anchorScrollDelta(30,50,10,20),10)
globalThis.CSS={escape:value=>value}
let frame
globalThis.requestAnimationFrame=callback=>{frame=callback;return 1}
function pane(top,anchorTop){
  const events={}
  const row={matches:()=>true,getClientRects:()=>[{}],
    getBoundingClientRect:()=>({top:top+anchorTop-result.scrollTop})}
  const result={scrollTop:0,scrollHeight:1000,clientHeight:200,firstElementChild:null,
    addEventListener:(name,callback)=>events[name]=callback,
    removeEventListener:(name,callback)=>{if(events[name]===callback)delete events[name]},
    getBoundingClientRect:()=>({top}),
    contains:candidate=>candidate===row,querySelector:()=>row,
    scroll:()=>events.scroll?.()}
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

// An obsolete overflow scan must stop at its next yield after a file switch.
let resumeYield, notifications=0, visits=0
const unique=new Proxy(Array.from({length:10000},(_,i)=>anchor('U-'+i)),{
  get(target,key,receiver){
    if(typeof key==='string'&&/^\d+$/.test(key))visits++
    return Reflect.get(target,key,receiver)
  }
})
const switchable=createScrollAnchorResolver({
  yieldControl:()=>new Promise(done=>{resumeYield=done}),
  onReady:()=>notifications++
})
async function releaseSlice(){resumeYield();await Promise.resolve();await Promise.resolve()}
assert.equal(switchable(unique,'U-9999'),null)
while(!notifications)await releaseSlice()
assert.equal(switchable(unique,'U-9999'),null)
const beforeSwitch=visits
assert.equal(switchable(unique,'U-1').artifact,'U-1')
await releaseSlice()
assert.equal(visits,beforeSwitch,'obsolete scan stops before reading another slice')
assert.equal(notifications,2)
assert.equal(switchable(unique,'U-9998'),null)
while(notifications<3)await releaseSlice()
assert.equal(switchable(unique,'U-9998').artifact,'U-9998')
assert.equal(switchable(unique,'U-9000'),null)
const explicitAnchor=anchor('U-9000')
assert.equal(switchable(unique,'U-9000',explicitAnchor),explicitAnchor)
const beforeExplicit=visits
await releaseSlice()
assert.equal(visits,beforeExplicit,'explicit selection cancels the pending search')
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

// Repeated scroll frames reuse mounted rows, while a replaced row is found again.
const cachedLeft=pane(0,50),cachedRight=pane(0,90)
let queries=0
for(const p of [cachedLeft,cachedRight]){
  const original=p.querySelector
  const row=original()
  row.matches=()=>true
  p.contains=candidate=>candidate===row
  p.querySelector=()=>{queries++;return row}
}
const cachedSync=setupAnchorScrollSync({setAttribute(){}},[cachedLeft,cachedRight])
cachedSync.setPair(anchor('LEFT'),anchor('RIGHT'))
cachedSync.setEnabled(true)
for(let i=0;i<100;i++){cachedLeft.scroll();frame()}
assert.equal(queries,2,'scroll frames reuse the mounted rows')
cachedLeft.contains=()=>false // The old source window was unmounted.
cachedLeft.scroll();frame()
assert.equal(queries,3,'a replaced row is queried again')
cachedSync.dispose()

// A new selection may render after synchronization was enabled. Retry when
// its actual rows mount, and disconnect the observer once they are available.
let mounted=false, observed=null, disconnected=0
globalThis.MutationObserver=class{
  constructor(callback){observed=callback}
  observe(){}
  disconnect(){disconnected++}
}
const deferredLeft=pane(0,50),deferredRight=pane(0,90)
const queryRight=deferredRight.querySelector
deferredRight.querySelector=()=>mounted?queryRight():null
const deferredButton={setAttribute(){}}
const deferred=setupAnchorScrollSync(deferredButton,[deferredLeft,deferredRight])
deferred.setPair(anchor('L1'),anchor('R1'))
deferredButton.onclick()
assert.match(deferredButton.textContent,/待機/)
mounted=true
observed();frame()
assert.equal(deferredRight.scrollTop,40)
assert.ok(disconnected>0)
deferredRight.scrollTop=0
deferred.setPair(anchor('L2'),anchor('R2'))
frame()
assert.equal(deferredRight.scrollTop,40,'changing the selected pair realigns the panes')
deferredButton.onclick()
delete globalThis.MutationObserver
// Closing a comparison releases listeners and any scheduled alignment.
let canceled=0
globalThis.cancelAnimationFrame=()=>canceled++
const disposableLeft=pane(0,50),disposableRight=pane(0,90),disposableButton={setAttribute(){}}
const disposable=setupAnchorScrollSync(disposableButton,[disposableLeft,disposableRight])
disposable.setPair(first,second)
disposable.setEnabled(true)
disposableLeft.scroll()
disposable.dispose()
assert.equal(disposable.enabled,false)
assert.equal(disposableButton.onclick,null)
assert.equal(canceled,1)
disposableLeft.scroll() // No listener remains on the detached pane.
console.log('Anchor scroll synchronization passed')
