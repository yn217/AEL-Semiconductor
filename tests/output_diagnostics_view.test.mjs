import assert from 'node:assert/strict'
import {renderOutputDiagnostics} from '../viewer/services/planner-workbench.mjs'

class Element {
  constructor(tag,doc){this.tag=tag;this.ownerDocument=doc;this.children=[];this.style={};this.textContent=''}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(...nodes){this.children=nodes}
  setAttribute(name,value){this[name]=value}
}
const doc={createElement:tag=>new Element(tag,doc)},host=doc.createElement('div')
const diagnostics=Array.from({length:51},(_,i)=>({kind:'TRN-004',certainty:'CONFIRMED_STRUCTURAL',
  obligationKey:['OCC-'+i,'P','v1','pass'],evidence:{reason:'MISSING_RECORD',line:1}}))
renderOutputDiagnostics(host,{termination:'NORMAL',expectedCount:51,returnedRecordCount:1,acceptedCount:1,
  remaining:diagnostics,review:[],diagnostics,structuralComplete:false},'<unsafe>')
assert.match(host.children[0].textContent,/返却record 1/)
const [, ,nav,list,detail]=host.children
assert.equal(list.children.length,50)
nav.children[2].onclick()
assert.equal(list.children.length,1)
assert.equal(nav.children[0].disabled,false)
list.children[0].onclick()
assert.match(detail.textContent,/<unsafe>/)
assert.match(detail.textContent,/OCC-50/)
console.log('output diagnostics view: PASS')
