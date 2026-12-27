import assert from 'node:assert/strict'
import {setupDiagramPreviews} from '../viewer/features/spec-rtl/diagram-preview.mjs'

let toggle,requests=0,parses=0,snapshot={snapshotId:'v1',session:'s'}
class Details {
  dataset={diagramPreview:'DIAG'}
  open=true
  isConnected=true
  canvas={textContent:'',shadowRoot:null,attachShadow(){
    return this.shadowRoot={firstElementChild:null,replaceChildren(node){this.firstElementChild=node},append(){}}
  }}
  querySelector(){return this.canvas}
}
globalThis.HTMLDetailsElement=Details
globalThis.document={addEventListener(type,handler){toggle=handler},importNode(node){return node},
  createTextNode(text){return {text}}}
globalThis.DOMParser=class {
  parseFromString(){parses++;return {documentElement:{localName:'svg',namespaceURI:'http://www.w3.org/2000/svg',setAttribute(){}},querySelector(){return null}}}
}
setupDiagramPreviews(async()=>{requests++;return {ok:true,json:async()=>({svg:'<svg/>'})}},()=>snapshot)
const details=new Details()
async function change(open){details.open=open;toggle({target:details});await new Promise(resolve=>setImmediate(resolve))}
await change(true)
assert.equal(requests,1);assert.equal(parses,1)
const svg=details.canvas.shadowRoot.firstElementChild
await change(false);await change(true)
assert.equal(details.canvas.shadowRoot.firstElementChild,svg)
assert.equal(requests,1);assert.equal(parses,1)
snapshot={snapshotId:'v2',session:'s'}
await change(false);await change(true)
assert.equal(requests,2);assert.equal(parses,2)
// Closed previews are bounded. Older SVG trees are released and reloaded.
await change(false)
for(let i=0;i<5;i++){
  const other=new Details()
  toggle({target:other});await new Promise(resolve=>setImmediate(resolve))
  other.open=false;toggle({target:other})
}
await change(true)
assert.equal(requests,8);assert.equal(parses,8)
console.log('Diagram preview cache: PASS')
