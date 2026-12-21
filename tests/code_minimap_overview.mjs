import assert from 'node:assert/strict'
import {validateSourceOverview,overviewLineAt} from '../viewer/code-minimap.mjs'
const data={artifactId:'A',contentHash:'H',lines:4,kind:'line_byte_density',bins:[[1,3,12],[3,5,8]]}
assert.equal(validateSourceOverview(data,'A','H',4),true)
assert.equal(validateSourceOverview(data,'A','old',4),false)
assert.equal(validateSourceOverview({...data,bins:[[1,2,2],[3,5,4]]},'A','H',4),false)
assert.equal(validateSourceOverview({...data,bins:[[1,5,-1]]},'A','H',4),false)
assert.deepEqual([-1,0,.5,1,2].map(f=>overviewLineAt(f,5)),[1,1,3,5,5])
