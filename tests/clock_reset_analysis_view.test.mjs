import assert from 'node:assert/strict'
import test from 'node:test'
import {renderClockResetAnalysis} from '../viewer/features/contracts/clock-reset-domain.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.textContent=''}
  append(...c){this.children.push(...c)}
  replaceChildren(...c){this.children=c}
}
const doc={createElement:t=>new Element(t)}
test('analysis distinguishes candidate safety and unknown reset completion',()=>{
  const host=new Element('div')
  renderClockResetAnalysis(doc,host,{status:'candidate',mode:'func',resets:[{signalRef:'rst',completion:'unknown'}],
    crossings:[{id:'CX',category:'unknown'}]})
  assert.match(host.children[0].textContent,/安全性未証明/)
  assert.match(host.children[1].textContent,/rst.*未判定/)
  assert.equal(host.children[2].tag,'details')
  renderClockResetAnalysis(doc,host,{status:'unknown',reason:'mode_not_declared'})
  assert.match(host.children[0].textContent,/未判定/)
})
