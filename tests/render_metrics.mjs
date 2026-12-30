import assert from 'node:assert/strict'
import {summarizeSamples,createInitialPaneReadiness,setupRenderMetrics} from '../viewer/rendering/render-metrics.mjs'
assert.equal(summarizeSamples([]),null)
assert.deepEqual(summarizeSamples([4,1,3,2]),{samples:4,p50Ms:2,p95Ms:4,p99Ms:4,p99SampleSufficient:false,maxMs:4})
const values=Array.from({length:30},(_,i)=>i+1)
assert.deepEqual(summarizeSamples(values),{samples:30,p50Ms:15,p95Ms:29,p99Ms:30,p99SampleSufficient:false,maxMs:30})
assert.equal(summarizeSamples(Array.from({length:100},(_,i)=>i+1)).p99Ms,99)
assert.equal(summarizeSamples(Array(100).fill(1)).p99SampleSufficient,true)
assert.deepEqual(values,Array.from({length:30},(_,i)=>i+1))
const ready=createInitialPaneReadiness()
const event=(pane,requirementId='REQ-1',hydrated=true,windowMove=false,painted=true)=>({pane,requirementId,hydrated,windowMove,painted})
assert.equal(ready(event('spec','REQ-1',false)),false)
assert.equal(ready(event('spec')),false)
assert.equal(ready(event('rtl','REQ-2')),false)
assert.equal(ready(event('rtl','REQ-1',true,true)),false)
assert.equal(ready(event('rtl','REQ-1',true,false,false)),false)
assert.equal(ready(event('rtl')),true)
assert.equal(ready(event('rtl')),false)
const changed=createInitialPaneReadiness()
assert.equal(changed(event('spec','REQ-1')),false)
assert.equal(changed(event('rtl','REQ-2')),false)
assert.equal(changed(event('spec','REQ-2')),true)
class Element {
  constructor(){this.children=[];this.parts=new Map();this.attributes=new Map()}
  append(child){this.children.push(child)}
  setAttribute(key,value){this.attributes.set(key,value)}
  removeAttribute(key){this.attributes.delete(key)}
  hasAttribute(key){return this.attributes.has(key)}
  querySelector(key){if(!this.parts.has(key))this.parts.set(key,new Element());return this.parts.get(key)}
  showModal(){this.open=true}
  close(){this.open=false}
  remove(){this.removed=true}
}
globalThis.window=new EventTarget()
globalThis.document=new EventTarget()
const footer=new Element(), body=new Element()
document.body=body
document.documentElement=new Element()
document.querySelector=key=>key==='footer'?footer:null
document.createElement=()=>new Element()
Object.assign(globalThis,{innerWidth:1280,innerHeight:720,devicePixelRatio:1})
let stopped=0
const stop=setupRenderMetrics({snapshotId:'snap',profileId:'default'},{initialStartup:false,onStop:()=>stopped++})
const dialog=body.children[0]
assert.equal(document.documentElement.hasAttribute('data-render-metrics'),true)
footer.children[0].onclick()
let report=JSON.parse(dialog.querySelector('pre').textContent)
assert.equal(report.mode,'enabled during session')
assert.deepEqual(report.firstPaneMs,{})
function emit(type,detail){const event=new Event(type);event.detail=detail;window.dispatchEvent(event)}
document.dispatchEvent(new Event('click'))
emit('sael:selection-start',{id:'REQ-1'})
emit('sael:operation-timing',{operation:'verification-save',phase:'commit',outcome:'success',ms:250})
emit('sael:render-phase',{phase:'matrix-filter-response',ms:251})
emit('sael:render-phase',{phase:'matrix-filter-paint',ms:307})
emit('sael:pane-rendered',{pane:'rtl',requirementId:'REQ-1',linked:true,painted:false,hydrated:true})
document.dispatchEvent(new Event('change'))
emit('sael:selection-start',{id:'REQ-2',epoch:2})
emit('sael:selection-painted',{id:'REQ-2',epoch:1})
emit('sael:selection-painted',{id:'REQ-2',epoch:2})
emit('sael:pane-rendered',{pane:'rtl',requirementId:'REQ-2',painted:true,hydrated:false})
emit('sael:pane-rendered',{pane:'rtl',requirementId:'REQ-2',painted:true,hydrated:true})
dialog.querySelector('[data-refresh]').onclick()
report=JSON.parse(dialog.querySelector('pre').textContent)
assert.equal(report.operationTimings['verification-save/commit/success'].p95Ms,250)
assert.equal(report.selectionToRtl.samples,1)
assert.equal(report.selectionToHighlight.samples,1)
assert.equal(report.byCacheMode.unknown.selection_highlight.samples,1)
assert.equal(report.outcomes.selection.completed,1)
assert.equal(report.outcomes.selection.superseded,1)
assert.equal(report.phases['matrix-filter-response'].p95Ms,251)
assert.equal(report.phases['matrix-filter-paint'].p95Ms,307)
await new Promise(resolve=>setTimeout(resolve,0))
emit('sael:selection-start',{id:'REQ-3',epoch:3})
emit('sael:selection-painted',{id:'REQ-3',epoch:3})
dialog.querySelector('[data-refresh]').onclick()
report=JSON.parse(dialog.querySelector('pre').textContent)
assert.equal(report.rawTrials.filter(t=>t.operationId==='selection_highlight').at(-1).correct,false)
dialog.querySelector('[data-reset]').onclick()
assert.equal(JSON.parse(dialog.querySelector('pre').textContent).outcomes.selection.completed,0)
dialog.querySelector('[data-stop]').onclick()
stop()
assert.equal(stopped,1)
assert.equal(dialog.removed,true)
assert.equal(footer.children[0].removed,true)
assert.equal(document.documentElement.hasAttribute('data-render-metrics'),false)
console.log('render metrics percentiles OK')

import {createTrialBuffer} from '../viewer/rendering/render-metrics.mjs'
const bounded=createTrialBuffer(3)
for(let i=0;i<5;i++)bounded.push(i)
assert.deepEqual(bounded.values(),[2,3,4])
assert.equal(bounded.dropped,2)
bounded.clear()
assert.deepEqual(bounded.values(),[])
assert.equal(bounded.dropped,0)

// A startup that never renders a usable pane must produce a timeout trial.
const stopStartup=setupRenderMetrics({snapshotId:'snap',profileId:'default'},{startupTimeoutMs:0})
const startupDialog=body.children.at(-1)
await new Promise(resolve=>setTimeout(resolve,10))
emit('sael:pane-rendered',{pane:'spec',requirementId:'REQ-1',hydrated:true})
emit('sael:pane-rendered',{pane:'rtl',requirementId:'REQ-1',hydrated:true,painted:true})
startupDialog.querySelector('[data-refresh]').onclick()
const startupReport=JSON.parse(startupDialog.querySelector('pre').textContent)
assert.equal(startupReport.interactiveMs,null)
assert.equal(startupReport.rawTrials.filter(t=>t.operationId==='initial_display').length,1)
assert.equal(startupReport.rawTrials[0].outcome,'timeout')
stopStartup()
