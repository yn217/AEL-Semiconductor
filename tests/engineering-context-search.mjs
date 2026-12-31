import assert from 'node:assert/strict'
import {searchContextMetadata,contextJudgmentAxes} from '../viewer/features/workflow/engineering-context.mjs'

const context={requirementId:'REQ-1',title:'FIFO',statement:'empty read',patterns:[{id:'P1'}],
  anchors:[{id:'A1',path:'spec/FIFO.md',artifact:'S1'},{id:'A2',path:'rtl/fifo.sv',artifact:'R1'}],
  links:[{id:'P1',label:'FIFO pattern',area:'verification'}]}
const first=searchContextMetadata(context,'ＦＩＦＯ',0,2)
assert.equal(first.total,4)
assert.equal(first.next,2)
assert.equal(searchContextMetadata(context,'fifo',first.next,2).next,null)
assert.equal(searchContextMetadata(context,'unloaded source text').total,0)
const axes=Object.fromEntries(contextJudgmentAxes(context).map(a=>[a.axis,a.value]))
assert.equal(axes.verificationPattern,'present')
assert.equal(axes.executionState,null)
assert.equal(axes.result,null)
assert.equal(axes.humanApproval,null)
