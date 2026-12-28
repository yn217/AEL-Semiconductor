import assert from 'node:assert/strict'
import test from 'node:test'
import {renderClockResetAnalysis,renderResetScenario} from '../viewer/features/contracts/clock-reset-domain.mjs'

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

test('reset scenario labels the selected target as hypothetical',()=>{
  const host=new Element('div')
  renderResetScenario(doc,host,{status:'hypothetical',target:'clk_b',completion:'pending',qualifyingEdge:'posedge'})
  assert.match(host.children[0].textContent,/仮定.*clk_b.*pending.*選択対象のみ/)
  renderResetScenario(doc,host,{status:'unknown',reason:'reset_target_not_declared'})
  assert.match(host.children[0].textContent,/未判定/)
})
