import assert from 'node:assert/strict'
import {workflows,scenarios} from '../viewer/components/workflow-navigator.mjs'

assert.equal(workflows.length,8)
assert.equal(scenarios.length,20)
assert.equal(new Set(scenarios.map(s=>s.id)).size,20)
for(const w of workflows){
  assert.ok(w.scenarios.every(n=>scenarios.some(s=>s.number===n)))
  assert.ok(w.next.every(id=>workflows.some(v=>v.id===id)))
}
for(const s of scenarios)assert.ok(s.goal&&s.actions.length)
