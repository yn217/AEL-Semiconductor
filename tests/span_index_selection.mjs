import assert from 'node:assert/strict'
import {buildSpanIndexes,anchorsInSelection} from '../viewer/span-index.js'

let reads=0
function anchor(id,startLine,startColumn,endLine,endColumn){
  const span={startLine,startColumn,endLine,endColumn}
  return {id,kind:'Anchor',valid:true,artifact:'SPEC',
    get snapshot(){reads++;return {span}}}
}
const rows=Array.from({length:10000},(_,i)=>anchor('A'+i,i+1,2,i+1,5))
rows.push(anchor('LONG',1,1,10000,1),anchor('BOUNDARY',9000,2,9001,1))
const index=buildSpanIndexes(rows).get('SPEC')
const ids=(a,b,c,d)=>[...anchorsInSelection(index,a,b,c,d)].map(x=>x.id).sort()
reads=0
assert.deepEqual(ids(9999,3,9999,4),['A9998','LONG'])
assert.ok(reads<100,'unrelated intervals must be pruned')
assert.deepEqual(ids(9001,1,9001,2),['LONG'])
assert.deepEqual(ids(9000,4,9001,3),['A8999','A9000','BOUNDARY','LONG'])
assert.deepEqual(ids(1,2,1,2),[])
assert.deepEqual([...anchorsInSelection(null,1,1,1,2)],[])
