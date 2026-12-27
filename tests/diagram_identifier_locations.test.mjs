import test from 'node:test'
import assert from 'node:assert/strict'
import {identifierLocations,collectCandidateSources} from '../viewer/features/waveform/diagram-wave-candidates.mjs'

test('identifier locations retain Unicode columns and omit comments and strings',()=>{
  const rows=identifierLocations('é foo // hidden\nassign bar = "ignored"; /* x */ baz',
    {startLine:8,startColumn:4})
  assert.deepEqual(rows,[
    {word:'foo',span:{startLine:8,startColumn:6,endLine:8,endColumn:9}},
    {word:'bar',span:{startLine:9,startColumn:8,endLine:9,endColumn:11}},
    {word:'baz',span:{startLine:9,startColumn:33,endLine:9,endColumn:36}}
  ])
})

test('candidate source references carry the pinned RTL artifact and exact span',async()=>{
  const rows=await collectCandidateSources([{artifactId:'RTL',span:{startLine:4,startColumn:3,endLine:4,endColumn:15}}],
    [{id:'RTL',artifactKind:'rtl',hash:'abc',path:'fifo.sv'}],async path=>{
      assert.equal(path,'/api/range/RTL/abc/4/3/4/15')
      return {ok:true,json:async()=>({text:'assign ready'})}
    },new AbortController().signal)
  assert.deepEqual(rows,[{word:'ready',artifact:'RTL',hash:'abc',path:'fifo.sv',
    span:{startLine:4,startColumn:10,endLine:4,endColumn:15}}])
})
