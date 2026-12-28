import assert from 'node:assert/strict'
import {applyTablist} from '../viewer/components/accessibility.mjs'

const doc={activeElement:null}
globalThis.document=doc
function tab(selected=false,disabled=false){
  return {disabled,id:'tab',tabIndex:0,attrs:{'aria-selected':String(selected)},
    getAttribute(k){return this.attrs[k]},setAttribute(k,v){this.attrs[k]=v},
    focus(){doc.activeElement=this},click(){this.clicked=true}}
}
const tabs=[tab(true),tab(false,true),tab()]
const bar={ownerDocument:doc,setAttribute(){},querySelectorAll(){return tabs}}
applyTablist(bar,'files',null)
tabs[0].focus()
function key(extra={}){
  const event={key:'ArrowRight',preventDefault(){this.prevented=true},...extra}
  bar.onkeydown(event);return event
}
assert.equal(key({ctrlKey:true}).prevented,undefined)
assert.equal(key({isComposing:true}).prevented,undefined)
assert.equal(key().prevented,true)
assert.equal(doc.activeElement,tabs[2]);assert.equal(tabs[2].clicked,true)
key();assert.equal(doc.activeElement,tabs[0])
assert.equal(tabs[1].tabIndex,-1)
console.log('tablist keyboard: ok')
