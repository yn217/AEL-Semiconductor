import assert from 'node:assert/strict'
import {createSelectionContext,createSelectionChangePublisher} from '../viewer/state/selection-context.mjs'

const context=createSelectionContext({project:'P',profile:'F',snapshotId:'S',revisionId:'S',instance:'u0'})
context.select('Requirement','REQ-A')
const selection={projectId:'P',profileId:'F',snapshotId:'S',instanceId:'u0',
  tableId:'TABLE-1',caseId:'CASE-1',previewDigest:'D1',assignments:{rd_en:'1',full:'1'}}
const selected=context.setCondition(selection)
selection.assignments.full='0'
assert.equal(selected.condition.assignments.full,'1')
assert.ok(Object.isFrozen(selected.condition.assignments))
const checkpoint=context.checkpoint()
for(const invalid of [{snapshotId:'other'},{profileId:'other'},{instanceId:'u1'},{projectId:'other'},
  {assignments:{full:1}},{assignments:{}}]){
  assert.equal(context.setCondition({...selection,...invalid}).revision,selected.revision)
}
context.select('Requirement','REQ-B')
assert.equal(context.value().condition,null)
assert.equal(context.restore(checkpoint),true)
assert.equal(context.value().condition.assignments.full,'1')
assert.equal(context.restore({...checkpoint,condition:{...checkpoint.condition,instanceId:'u1'}}),false)
context.setCondition(null)
assert.equal(context.value().condition,null)

// Explicitly scoped selections cannot cross project, profile, snapshot or instance.
const scope={projectId:'P',profileId:'F',snapshotId:'S',instanceId:'u0'}
context.select('Requirement','REQ-A',{scope})
const before=context.checkpoint()
for(const key of Object.keys(scope)){
  context.select('Requirement','REQ-B',{scope:{...scope,[key]:'other'}})
  assert.equal(context.value().primary.id,'REQ-A')
  assert.equal(context.restore({...before,primary:{...before.primary,scope:{...scope,[key]:'other'}}}),false)
}

// Derived pane paints do not create selection events. Returning to A does.
const publish=createSelectionChangePublisher()
const a=publish(context.value(),{originPaneId:'spec',interactionKind:'user'})
assert.equal(a.originPaneId,'spec')
assert.equal(a.interactionKind,'user')
assert.equal(publish(context.pane('rtl','Artifact','RTL-1')),null)
const b=publish(context.select('Requirement','REQ-B',{scope}),{interactionKind:'user'})
const again=publish(context.select('Requirement','REQ-A',{scope}),{interactionKind:'restore'})
assert.notEqual(a.eventId,b.eventId)
assert.notEqual(a.eventId,again.eventId)
assert.ok(again.contextRevision>b.contextRevision)
assert.equal(again.interactionKind,'restore')

// Unordered related targets use scoped, revisioned identity; navigation lists
// still retain their supplied order through setRelated.
const targets=[{kind:'Artifact',id:'rtl/a.sv',scope,revisionId:'r1'},
  {kind:'Artifact',id:'rtl/b.sv',scope,revisionId:'r1'}]
const set=context.setRelatedSet(targets)
assert.equal(context.setRelatedSet([...targets].reverse()).revision,set.revision)
assert.equal(context.setRelatedSet([targets[0],targets[0]]).revision,set.revision)
assert.equal(context.setRelatedSet([{...targets[0],scope:{...scope,projectId:'other'}}]).revision,set.revision)
assert.ok(context.setRelatedSet([targets[0],{...targets[0],revisionId:'r2'}]).revision>set.revision)
const savedSet=context.checkpoint()
context.setRelatedSet([])
assert.equal(context.restore(savedSet),true)
assert.deepEqual(context.value().related.map(x=>x.revisionId),['r1','r2'])
