import assert from 'node:assert/strict'
import {summarizeSamples,createInitialPaneReadiness,setupRenderMetrics} from '../viewer/render-metrics.mjs'
assert.equal(summarizeSamples([]),null)
assert.deepEqual(summarizeSamples([4,1,3,2]),{samples:4,p50Ms:2,p95Ms:4,maxMs:4})
const values=Array.from({length:30},(_,i)=>i+1)
assert.deepEqual(summarizeSamples(values),{samples:30,p50Ms:15,p95Ms:29,maxMs:30})
assert.deepEqual(values,Array.from({length:30},(_,i)=>i+1))
const ready=createInitialPaneReadiness()
const event=(pane,requirementId='REQ-1',hydrated=true,windowMove=false)=>({pane,requirementId,hydrated,windowMove})
assert.equal(ready(event('spec','REQ-1',false)),false)
assert.equal(ready(event('spec')),false)
assert.equal(ready(event('rtl','REQ-2')),false)
assert.equal(ready(event('rtl','REQ-1',true,true)),false)
assert.equal(ready(event('rtl')),true)
assert.equal(ready(event('rtl')),false)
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
const report=JSON.parse(dialog.querySelector('pre').textContent)
assert.equal(report.mode,'enabled during session')
assert.deepEqual(report.firstPaneMs,{})
dialog.querySelector('[data-stop]').onclick()
stop()
assert.equal(stopped,1)
assert.equal(dialog.removed,true)
assert.equal(footer.children[0].removed,true)
assert.equal(document.documentElement.hasAttribute('data-render-metrics'),false)
console.log('render metrics percentiles OK')
