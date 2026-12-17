import assert from 'node:assert/strict'
import {traceEdges,visibleSpanRow} from '../viewer/trace-edges.mjs'

const anchor=(id,artifact,startLine,endLine=startLine)=>({id,artifact,valid:true,
  snapshot:{span:{startLine,endLine,startColumn:1,endColumn:4}}})
const sources=[anchor('S1','SPEC',2),anchor('S2','SPEC',8)]
const destinations=[anchor('D1','RTL',12),anchor('D2','RTL',22)]
const requirement={id:'REQ',sourceAnchors:['S1','S2']}
const db=new Map([...sources,...destinations].map(a=>[a.id,a]))
const impact={targets:[
  {anchor:destinations[0],refs:[{t:{id:'T1',reviewState:'approved'},node:{id:'REQ'}},
    {t:{id:'T2',reviewState:'approved'},node:{id:'CHILD'}}]},
  {anchor:destinations[1],refs:[{t:{id:'T3',reviewState:'proposed'},node:{id:'REQ'}}]}
]}
const find=id=>db.get(id)
assert.deepEqual(traceEdges(impact,requirement,find,{artifact:'RTL'}).map(e=>[e.source.id,e.dest.id]),
  [['S1','D1'],['S2','D1']])
assert.deepEqual(traceEdges(impact,requirement,find,{artifact:'RTL',onlyAnchor:'D2'}),[])
assert.equal(traceEdges(impact,requirement,find,{artifact:'RTL',onlyAnchor:'D2',includeProposed:true}).length,2)
assert.equal(traceEdges(impact,requirement,find,{artifact:'RTL'},1).length,1)
let reads=0
const rows=Array.from({length:100000},(_,i)=>({dataset:{sourceLine:String(i+1)},
  getBoundingClientRect(){reads++;return {top:i*10,bottom:i*10+10}}}))
const bounds={top:500000,bottom:500100,width:200,height:100}
assert.deepEqual(visibleSpanRow(rows,{startLine:49999,endLine:50002},bounds),{y:500005})
assert.equal(visibleSpanRow(rows,{startLine:1,endLine:10},bounds),null)
assert.ok(reads<50)
console.log('Trace edge geometry: PASS')
