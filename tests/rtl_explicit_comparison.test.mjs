import assert from 'node:assert/strict'
import {compareExplicitAspect} from '../viewer/features/spec-rtl/explicit-comparison.mjs'

const rows=compareExplicitAspect('width',{width:8,signed:true,state:'4'},{width:7,signed:false})
assert.deepEqual(rows.map(r=>r.state),['MISMATCH_CANDIDATE','MISMATCH_CANDIDATE','UNKNOWN','UNKNOWN','UNKNOWN'])
assert.equal(compareExplicitAspect('timing',{phase:'NBA'},{phase:'NBA'})[1].state,'MATCH_CANDIDATE')
assert.equal(compareExplicitAspect('width',{width:8},{width:'8'})[0].state,'MISMATCH_CANDIDATE')
