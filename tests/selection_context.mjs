import assert from 'node:assert/strict'
import {createSelectionContext,describeSelection} from '../viewer/state/selection-context.mjs'

const c=createSelectionContext({project:'P',profile:'F',revisionId:'R'})
c.select('Requirement','REQ-A')
const a=c.begin('source')
c.select('Requirement','REQ-B')
c.select('Requirement','REQ-A')
assert.equal(c.accepts(a),false)
const b=c.begin('source'), newer=c.begin('source')
assert.equal(c.accepts(b),false)
assert.equal(c.accepts(newer),true)
c.mode('pattern')
assert.equal(c.accepts(newer),false)
assert.equal(describeSelection(c.value()),'F · REQ-A')
const old=c.value(), span=Object.freeze({startLine:3,endLine:4})
const pane=c.pane('rtl','Artifact','RTL-A',span)
assert.equal(pane.panes.rtl.id,'RTL-A')
assert.equal(old.panes.rtl,undefined)
assert.equal(c.select('Requirement','REQ-B').panes.rtl,undefined)

// Re-selecting the same target preserves pane position and in-flight work.
c.pane('rtl','Artifact','RTL-B',span)
const same=c.begin('rtl',{pane:'rtl'})
const revision=c.value().revision
assert.equal(c.select('Requirement','REQ-B').revision,revision)
assert.equal(c.value().panes.rtl.id,'RTL-B')
assert.equal(c.accepts(same),true)
assert.equal(c.select('Component','REQ-B').panes.rtl,undefined)
assert.equal(c.accepts(same),false)

// Reverse completion must never revive an earlier selection, including A→B→A.
{
  const context=createSelectionContext({project:'fifo',profile:'default',revisionId:'S1'})
  const tickets=[]
  for(let i=0;i<100;i++){
    const id=i%2===0?'REQ-A':'REQ-B'
    context.select('Requirement',id)
    tickets.push(context.begin('source',{target:id,scope:'source-read'}))
  }
  const applied=[]
  for(let i=tickets.length-1;i>=0;i--)
    if(context.finish(tickets[i],'ok',{sequence:i}))applied.push(i)
  assert.deepEqual(applied,[99])
  assert.equal(context.view('source').data.sequence,99)
}
