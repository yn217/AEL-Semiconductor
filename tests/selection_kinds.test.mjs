import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createSelectionContext,createSelectionHistory,selectionKinds} from '../viewer/state/selection-context.mjs'

const schema=JSON.parse(readFileSync(new URL('../contracts/schemas/record.schema.json',import.meta.url)))
for(const ref of schema.oneOf){
  const kind=schema.$defs[ref.$ref.split('/').at(-1)].properties.kind.const
  assert.ok(selectionKinds.includes(kind),'Missing record kind '+kind)
}
const context=createSelectionContext({project:'P',snapshotId:'S',profile:'F'})
for(const kind of selectionKinds){
  const selected=context.select(kind,'id',{scope:{projectId:'P',snapshotId:'S',profileId:'F'}})
  assert.equal(selected.primary.kind,kind)
}
const before=context.value()
assert.equal(context.select('UnknownKind','other').revision,before.revision)
assert.equal(context.select('Requirement','other',{scope:[]}).revision,before.revision)
assert.equal(context.setRelated([{kind:'UnknownKind',id:'other'}]).revision,before.revision)

const timeline=createSelectionContext({project:'P',snapshotId:'S',profile:'F'})
const history=createSelectionHistory(timeline)
const event={snapshotId:'S',profileId:'F',instanceId:'u',domainId:'clk',eventId:'E1',origin:'observed',localEdge:1}
timeline.setTemporal(event);assert.equal(history.visit(),true)
timeline.setTemporal({...event,localEdge:2,phase:'sampled'});assert.equal(history.visit(),false)
timeline.setTemporal({...event,eventId:'E2'});assert.equal(history.visit(),true)
assert.equal(history.back(),true)
assert.equal(timeline.value().temporal.localEdge,2)
