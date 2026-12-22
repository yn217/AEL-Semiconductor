import assert from 'node:assert/strict'
import {topology,topologyView,layoutHierarchy} from '../viewer/features/spec-rtl/topology.js'

const layout=layoutHierarchy([{depth:0},{depth:1},{depth:1},{depth:2}],[[0,1],[0,2],[1,3]])
assert.equal(layout.positions[0].y,(layout.positions[1].y+layout.positions[2].y)/2)
assert.equal(layout.positions[1].y,layout.positions[3].y)
assert.ok(layout.positions[2].y>layout.positions[1].y)
assert.ok(layout.height<4*48)

const catalog=Array.from({length:100000},(_,i)=>({component:{id:'CMP-'+i,title:'Module '+i}}))
let reads=0
const project=item=>{reads++;return item.component}
const result=topology(catalog,40,project)
assert.equal(result.nodes.length,40)
assert.equal(result.omitted,99960)
assert.equal(reads,40)
reads=0
assert.match(topologyView(catalog,project),/省略・未処理 99960/)
assert.equal(reads,40)
const unsupported=Array.from({length:1000},(_,i)=>({id:'C'+i,typedComponent:{
  instanceCheck:{path:Array(9).fill('x')}}}))
const skipped=topology(unsupported,2)
assert.equal(skipped.nodes.length,0)
assert.equal(skipped.omitted,1000)
const nested=topology([{id:'C',typedComponent:{rtlCheck:{module:'leaf'},
  instanceCheck:{topModule:'top',path:['u'],status:'resolved'}}}])
assert.equal(nested.nodes.length,2)
assert.deepEqual(nested.edges,[[0,1]])
