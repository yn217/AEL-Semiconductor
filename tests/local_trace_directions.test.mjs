import test from 'node:test'
import assert from 'node:assert/strict'
import {localTraceDirections,localTraceDirectionStates} from '../viewer/rendering/local-trace-directions.mjs'

test('direction counts respect state, artifact, owner, exclusive ends and nearest ranges',()=>{
  const anchor=(id,artifact,startLine,endLine=startLine,endColumn=4)=>({id,artifact,valid:true,
    snapshot:{span:{startLine,startColumn:1,endLine,endColumn}}})
  const anchors=new Map([['S1',anchor('S1','SPEC',1)],['S2',anchor('S2','SPEC',5)],
    ['S3',anchor('S3','SPEC',7,8,1)]])
  const ref=(id,state='approved',owner='REQ')=>({node:{id:owner},t:{id,reviewState:state}})
  const impact={targets:[
    {anchor:anchor('D1','RTL',1),refs:[ref('T1'),ref('T1')]},
    {anchor:anchor('D2','RTL',5),refs:[ref('T2')]},
    {anchor:anchor('D3','RTL',9),refs:[ref('T3','proposed'),ref('T4','approved','OTHER')],
      staleRefs:[ref('T6','stale')]},
    {anchor:anchor('D4','OTHER',10),refs:[ref('T5')]}]}
  const options={artifact:'RTL',sourceArtifact:'SPEC',state:'approved',
    sourceWindow:{first:4,last:5},destinationWindow:{first:3,last:4}}
  const req={id:'REQ',sourceAnchors:['S1','S2','S3','S3']}
  const result=localTraceDirections(impact,req,id=>anchors.get(id),options)
  assert.deepEqual([result.above,result.below],[1,1])
  assert.equal(result.aboveTarget.span.startLine,1)
  assert.equal(result.belowTarget.span.startLine,5)
  assert.deepEqual([result.source.above,result.source.below],[1,1])
  assert.equal(result.source.belowTarget.span.startLine,7)
  const proposed=localTraceDirections(impact,req,id=>anchors.get(id),{...options,state:'proposed'})
  assert.deepEqual([proposed.above,proposed.below],[0,1])
  const states=localTraceDirectionStates(impact,req,id=>anchors.get(id),options).states
  assert.equal(states.approved.above,1)
  assert.equal(states.proposed.below,1)
  assert.equal(states.stale.below,1)
  assert.equal(states.stale.belowTarget.span.startLine,9)
  const selected=localTraceDirectionStates(impact,req,id=>anchors.get(id),
    {...options,selectedTraces:new Set(['T1','T3','T6'])}).states
  assert.deepEqual([selected.approved.above,selected.approved.below],[1,0])
  assert.equal(selected.proposed.belowTarget.span.startLine,9)
  assert.equal(selected.stale.belowTarget.span.startLine,9)
  assert.deepEqual([selected.approved.source.above,selected.approved.source.below],[1,1])
})
