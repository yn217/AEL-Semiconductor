import assert from 'node:assert/strict'
import {graphPositions,graphEdges,semanticDigest,applyLayout} from '../viewer/features/operation-combination/fsm-editor.mjs'

const fsm={states:[{id:'A'},{id:'B'}],transitions:[
  {id:'loop',from:'A',to:'A',guard:'hold'},
  {id:'ab1',from:'A',to:'B',guard:'x'},
  {id:'ab2',from:'A',to:'B',guard:'y'},
  {id:'ba',from:'B',to:'A',guard:'z'},
  {id:'bad',from:'missing',to:'A'}]}
const before=semanticDigest(fsm),positions=graphPositions(fsm)
const edges=graphEdges(fsm,positions)
assert.equal(edges.length,4)
assert.equal(edges[0].selfLoop,true)
assert.notEqual(edges[1].path,edges[2].path)
const layout=applyLayout({nodePositions:positions,viewport:{x:0,y:0,zoom:1}}, {type:'move',id:'A',x:30,y:40})
assert.deepEqual(graphPositions(fsm,layout).A,{x:30,y:40})
assert.equal(semanticDigest(fsm),before)
