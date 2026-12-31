// Test the real power view's selection callbacks using an in-memory DOM.
import assert from 'node:assert/strict'
import {renderPowerContract} from '../../viewer/features/contracts/power-contract.mjs'

class Node {
  constructor(tag) { this.tag=tag; this.dataset={}; this.children=[]; this.listeners={} }
  append(...nodes) { this.children.push(...nodes) }
  replaceChildren(...nodes) { this.children=nodes }
  setAttribute(k,v) { this[k]=v }
  addEventListener(k,fn) { this.listeners[k]=fn }
  createTHead() { const n=new Node('thead'); this.append(n); return n }
  createTBody() { const n=new Node('tbody'); this.append(n); return n }
  insertRow() { const n=new Node('tr'); this.append(n); return n }
}
globalThis.document={createElement: tag => new Node(tag)}
const host=new Node('host'), selected=[]
const view={snapshotId:'S1', states:[{id:'ON',domainLabel:'PD',colorIndex:0,supplyStatus:'on',
  clockPolicy:'running',resetPolicy:'off',anchor:'ANC-SPEC'}],
  sequence:[], diagnostics:[], evidence:[{id:'E1',kind:'rtl',layer:'rtl_extraction',status:'current',anchorRef:'ANC-RTL'},
    {id:'E2',kind:'pattern',layer:'verification_plan',status:'current',anchorRef:'ANC-TEST'},
    {id:'E3',kind:'waveform',layer:'execution_evidence',status:'stale',anchorRef:'ANC-OLD'}]}
renderPowerContract(host,view,{onSelect: x=>selected.push(x)})
const table=host.children.find(n=>n.dataset?.table==='states')
const state=table.children.find(n=>n.tag==='tbody').children[0]
state.listeners.click()
assert.equal(selected[0].anchor,'ANC-SPEC')
function all(node) { return [node,...(node.children||[]).flatMap(all)] }
const buttons=all(host).filter(n=>n.tag==='button')
for(const b of buttons) b.onclick()
assert.deepEqual(selected.slice(1).map(x=>x.anchor),['ANC-RTL','ANC-TEST'])
assert.equal(buttons[2].disabled,true)
