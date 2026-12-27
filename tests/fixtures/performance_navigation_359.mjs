import assert from 'node:assert/strict'
import {setupPerformanceContract} from '../../viewer/features/contracts/performance-contract.mjs'
import {performanceItemsForAnchor} from '../../viewer/features/contracts/performance-anchor-navigation.mjs'

class Node {
  constructor(tag) { this.tag=tag; this.dataset={}; this.children=[]; this.listeners={}; this.value=''; this.parts=new Map() }
  append(...nodes) { this.children.push(...nodes) }
  replaceChildren(...nodes) { this.children=nodes }
  setAttribute(k,v) { this[k]=v }
  addEventListener(k,fn) { this.listeners[k]=fn }
  querySelector(key) { if(!this.parts.has(key))this.parts.set(key,new Node(key)); return this.parts.get(key) }
  querySelectorAll() { return [] }
  close() { this.closed=true }
}
const body=new Node('body')
globalThis.document={body, createElement: tag=>new Node(tag), createTextNode: text=>({text})}
const view={status:'ok',budgets:[{budgetId:'B1',measurementId:'M1',status:'fail',anchorRefs:['ANC-SPEC','ANC-RTL']}],
  distribution:{status:'unknown'},timeline:{items:[{id:'T1',requestNs:0,responseNs:4,latencyNs:4,
    status:'complete',anchorRefs:['ANC-TEST']}],unknown:[]},stallCandidates:[]}
const jumps=[]
const controls=setupPerformanceContract(new Node('button'),{snapshot:{snapshotId:'S1'},profileId:'P1',
  request:async()=>({ok:true,json:async()=>({snapshotId:'S1',profileId:'P1',data:view})}),jump:id=>jumps.push(id)})
await controls.load()
const dialog=body.children[0]
dialog.querySelector('[data-pf-budgets]').children[0].listeners.click()
const selected=dialog.querySelector('[data-pf-selected]')
const links=selected.children.filter(n=>n.dataset?.pfAnchor)
assert.deepEqual(links.map(n=>n.dataset.pfAnchor),['ANC-SPEC','ANC-RTL'])
for(const link of links)link.onclick()
dialog.querySelector('[data-pf-timeline]').children[0].listeners.click()
selected.children.find(n=>n.dataset?.pfAnchor==='ANC-TEST').onclick()
assert.deepEqual(jumps,['ANC-SPEC','ANC-RTL','ANC-TEST'])
assert.deepEqual(performanceItemsForAnchor(view,'ANC-RTL'),[{kind:'budget',id:'B1/M1'}])
assert.deepEqual(performanceItemsForAnchor(view,'ANC-TEST'),[{kind:'transaction',id:'T1'}])
assert.deepEqual(performanceItemsForAnchor(view,'MISSING'),[])
