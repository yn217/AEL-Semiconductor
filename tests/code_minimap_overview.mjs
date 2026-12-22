import assert from 'node:assert/strict'
import {validateSourceOverview,overviewLineAt} from '../viewer/rendering/code-minimap.mjs'
const data={artifactId:'A',contentHash:'H',lines:4,kind:'line_byte_density',bins:[[1,3,12],[3,5,8]]}
assert.equal(validateSourceOverview(data,'A','H',4),true)
assert.equal(validateSourceOverview(data,'A','old',4),false)
assert.equal(validateSourceOverview({...data,bins:[[1,2,2],[3,5,4]]},'A','H',4),false)
assert.equal(validateSourceOverview({...data,bins:[[1,5,-1]]},'A','H',4),false)
assert.deepEqual([-1,0,.5,1,2].map(f=>overviewLineAt(f,5)),[1,1,3,5,5])

import {overviewAnchorBuckets} from '../viewer/rendering/code-minimap.mjs'
const anchor=(startLine,endLine,endColumn=2,artifact='A',valid=true)=>
  ({valid,artifact,snapshot:{span:{startLine,endLine,endColumn}}})
assert.deepEqual(await overviewAnchorBuckets([
  anchor(1,3,1),anchor(2,4),anchor(4,4,2,'B'),anchor(1,4,2,'A',false)
],'A',4),[1,2,1,1])
assert.equal(await overviewAnchorBuckets([anchor(1,1)],'A',0),null)
let yields=0, canceled=false
const many=Array.from({length:5000},()=>anchor(1,1000000))
const buckets=await overviewAnchorBuckets(many,'A',1000000,{yieldControl:async()=>{yields++}})
assert.equal(buckets.length,512)
assert.equal(buckets[0],5000)
assert.equal(buckets[511],5000)
assert.equal(yields,2)
assert.equal(await overviewAnchorBuckets(many,'A',1000000,{
  yieldControl:async()=>{canceled=true},cancel:()=>canceled
}),null)
