import assert from 'node:assert/strict'
import {compareExplicitAspect,explicitRequirementValues} from '../viewer/features/spec-rtl/explicit-comparison.mjs'

const rows=compareExplicitAspect('width',{width:8,signed:true,state:'4'},{width:7,signed:false})
assert.deepEqual(rows.map(r=>r.state),['MISMATCH_CANDIDATE','MISMATCH_CANDIDATE','UNKNOWN','UNKNOWN','UNKNOWN'])
assert.equal(compareExplicitAspect('timing',{phase:'NBA'},{phase:'NBA'})[1].state,'MATCH_CANDIDATE')
assert.equal(compareExplicitAspect('width',{width:8},{width:'8'})[0].state,'MISMATCH_CANDIDATE')
const requirement={selectedFieldId:'AC2',acceptance:[
  {id:'AC1',condition:'a',expected:'x'}, {id:'AC2',condition:'b',expected:'y',timing:'sample[n]'}]}
assert.deepEqual(explicitRequirementValues('guard',requirement),{condition:'b'})
assert.deepEqual(explicitRequirementValues('effect',requirement),{value:'y'})
assert.deepEqual(explicitRequirementValues('timing',requirement),{timing:'sample[n]'})
assert.deepEqual(explicitRequirementValues('width',requirement),{})
assert.deepEqual(explicitRequirementValues('guard',{acceptance:requirement.acceptance}),{})
