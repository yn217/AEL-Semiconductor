import test from 'node:test'
import assert from 'node:assert/strict'
import {identifierLocations,collectCandidateSources,candidateSourceWindow} from '../viewer/features/waveform/diagram-wave-candidates.mjs'

test('RTL source windows cover every half-open range and navigate back',()=>{
  const anchors=[{artifactId:'A',span:{startLine:4,startColumn:3,endLine:20,endColumn:7}},
    {artifactId:'B',span:{startLine:30,startColumn:2,endLine:38,endColumn:1}}]
  const first=candidateSourceWindow(anchors)
  const second=candidateSourceWindow(anchors,first.next)
  const third=candidateSourceWindow(anchors,second.next)
  const fourth=candidateSourceWindow(anchors,third.next)
  assert.deepEqual(first.anchor.span,{startLine:4,startColumn:3,endLine:12,endColumn:1})
  assert.deepEqual(second.anchor.span,{startLine:12,startColumn:1,endLine:20,endColumn:1})
  assert.deepEqual(third.anchor.span,{startLine:20,startColumn:1,endLine:20,endColumn:7})
  assert.deepEqual(candidateSourceWindow(anchors,fourth.previous).anchor,third.anchor)
  assert.equal(fourth.next,null)
})

test('identifier pages preserve source coordinates beyond the first 256 occurrences',()=>{
  const text=Array.from({length:600},(_,i)=>'sig'+i).join('\n')
  const span={startLine:9,startColumn:4,endLine:609,endColumn:1}
  const page=identifierLocations(text,span,{offset:256,limit:257})
  assert.equal(page.length,257)
  assert.deepEqual(page[0],{word:'sig256',span:{startLine:265,startColumn:1,endLine:265,endColumn:7}})
  assert.equal(identifierLocations(text,span,{offset:512,limit:257}).at(-1).word,'sig599')
})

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
