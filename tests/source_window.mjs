import assert from 'node:assert/strict'
import {latestSourceScroll} from '../viewer/features/spec-rtl/source-window.mjs'
const oldNode={}, pane={scrollLeft:7,scrollTop:120,contains:node=>node===oldNode}
assert.deepEqual(latestSourceScroll([0,20],pane,oldNode),[7,120])
assert.deepEqual(latestSourceScroll([0,20],pane,{}),[0,20])
assert.equal(latestSourceScroll(null,pane,oldNode),null)
import {linkedColumnPage,linkedSpanFirstColumn,linkedSpanLastLine} from '../viewer/features/spec-rtl/source-window.mjs'
import {firstRowAfter,reusableWindowRow,sourceColumnLength,sourceColumnOffsets,linkedColumnExcerpt,dirtyRowRuns,restoreSourceJump,changedHighlightRows,rtlPreviewMode,verificationPreviewMode,candidatePreviewOwner} from '../viewer/features/spec-rtl/source-window.mjs'
import {validSourceJumpSpan} from '../viewer/features/spec-rtl/source-window.mjs'
import {comparisonSourceFile,preferRtlEndpoint} from '../viewer/features/spec-rtl/source-window.mjs'
import {createDefaultArtifactLookup,initialRequirement} from '../viewer/features/spec-rtl/source-window.mjs'

const catalog=[{id:'PKG',artifactKind:'rtl',path:'rtl/pkg.sv'},
  {id:'TOP',artifactKind:'rtl',path:'rtl/top.sv'},
  {id:'SPEC',artifactKind:'spec',path:'specs/top.md'}]
const defaults=createDefaultArtifactLookup(catalog,['./rtl\\top.sv','rtl/pkg.sv'])
assert.equal(defaults('rtl'),'TOP')
assert.equal(defaults('spec'),'SPEC')
assert.equal(createDefaultArtifactLookup(catalog)('rtl'),'PKG')
assert.equal(defaults('sva'),undefined)
const component=(module,id,profiles=['default'])=>({profiles,extensions:{semiconductor:{rtlModule:module,rtlArtifactId:id}}})
assert.equal(createDefaultArtifactLookup(catalog,['rtl/pkg.sv'],{
  topModules:['top'],profileId:'default',components:[component('top','TOP')]
})('rtl'),'TOP')
assert.equal(createDefaultArtifactLookup(catalog,['rtl/pkg.sv'],{
  topModules:['top'],profileId:'default',components:[component('top','TOP',['other'])]
})('rtl'),'PKG')
assert.equal(createDefaultArtifactLookup(catalog,['rtl/pkg.sv'],{
  topModules:['top'],components:[component('top','TOP'),component('top','PKG')]
})('rtl'),'PKG')
const rootReq={kind:'Requirement',id:'REQ-1'}, childReq={kind:'Requirement',id:'REQ-2',parent:'REQ-1'}
const readableReq={kind:'Requirement',id:'REQ-3',parent:'REQ-1',sourcePreview:{valid:true}}
assert.equal(initialRequirement([rootReq,childReq,readableReq]),readableReq)
assert.equal(initialRequirement([rootReq,childReq]),childReq)
assert.equal(initialRequirement([rootReq]),rootReq)
assert.equal(initialRequirement([]),null)

assert.equal(comparisonSourceFile({follow:true,mounted:'OLD',fallback:'DEFAULT'}),null)
assert.equal(comparisonSourceFile({follow:true,anchor:{artifact:'APPROVED'},mounted:'OLD'}),'APPROVED')
assert.equal(comparisonSourceFile({follow:true,explicit:{artifact:'CANDIDATE'}}),'CANDIDATE')
assert.equal(comparisonSourceFile({follow:false,mounted:'OLD',fallback:'DEFAULT'}),'OLD')
assert.equal(comparisonSourceFile({follow:true,jump:'JUMP',explicit:{artifact:'OTHER'}}),'JUMP')

{
  const span={startLine:2,startColumn:3,endLine:2,endColumn:5}
  assert.equal(validSourceJumpSpan(span,2),true)
  assert.equal(validSourceJumpSpan(span,1),false)
  assert.equal(validSourceJumpSpan({...span,endColumn:3},2),false)
  assert.equal(validSourceJumpSpan({...span,startColumn:0},2),false)
  assert.equal(validSourceJumpSpan({...span,endLine:3,endColumn:1},3),true)
  assert.equal(validSourceJumpSpan(null,2),false)
}
import {sourceColumns} from '../viewer/features/spec-rtl/source-window.mjs'

// Long Unicode lines reuse their sparse column checkpoints across repaints.
{
  const text='甲😀乙'.repeat(1000)
  const first=sourceColumns(text), second=sourceColumns(text)
  assert.equal(first,second)
  assert.equal(second.length,3000)
  for(const column of [0,1,2,255,256,257,2999,3000,2]){
    assert.equal(second.offsetAt(column),[...text].slice(0,column).join('').length)
  }
  for(let i=0;i<129;i++)sourceColumns('😀'+String(i).padStart(4,'0').repeat(150))
  assert.notEqual(sourceColumns(text),first)
}

// Identical immutable paint indexes need no per-row queries.
{
  const index={}
  assert.deepEqual([...changedHighlightRows(index,index,1,['abc'],null,()=>{throw Error('unexpected query')})],[])
}
import {buildHighlightIndex,visibleHighlights,highlightLinesInWindow,buildPackedHighlight} from '../viewer/rendering/span-index.js'
import {visibleSourcePosition} from '../viewer/features/spec-rtl/source-window.mjs'
import {setFoldedSourceRows,visibleFoldedSourceRows} from '../viewer/features/spec-rtl/source-window.mjs'

// Folded scrolling reuses the paint-time list until the mounted window changes.
{
  const rows=[{},{}],fallback=[{}],pane={firstElementChild:{},childElementCount:4,
    querySelectorAll:()=>fallback}
  setFoldedSourceRows(pane,rows)
  assert.equal(visibleFoldedSourceRows(pane),rows)
  pane.childElementCount++
  assert.equal(visibleFoldedSourceRows(pane),fallback)
  setFoldedSourceRows(pane,null)
  assert.equal(visibleFoldedSourceRows(pane),fallback)
}
import {anchorPreviewWindow} from '../viewer/features/spec-rtl/source-window.mjs'

assert.deepEqual(anchorPreviewWindow({startLine:1,endLine:1}),{first:1,index:0,count:1})
assert.deepEqual(anchorPreviewWindow({startLine:10,endLine:40},2),{first:31,index:2,count:3})
assert.deepEqual(anchorPreviewWindow({startLine:10,endLine:40},99),{first:31,index:2,count:3})

// A sticky paging header obscures the first row. Hidden panes must retain
// their saved position instead of recording zero-sized geometry.
{
  const row=(line,top,bottom)=>({dataset:{sourceLine:String(line)},
    matches:()=>true,getBoundingClientRect:()=>({top,bottom})})
  const header={classList:{contains:name=>name==='paging'},getBoundingClientRect:()=>({height:32})}
  const pane={getClientRects:()=>[1],getBoundingClientRect:()=>({top:100}),scrollLeft:17,
    classList:{contains:()=>false},querySelector:()=>{throw Error('Unexpected DOM scan')},
    firstElementChild:header,children:[header,row(40,112,132),row(41,132,172),row(42,172,192)]}
  assert.deepEqual(visibleSourcePosition(pane,40),{line:41,scroll:[17,32]})
  assert.equal(visibleSourcePosition({...pane,getClientRects:()=>[]},40),null)
}

// Hidden folded rows have zero rectangles, so their positions are not ordered
// with the visible rows. Preserve the visible source line, not the next fold.
{
  const row=(line,top,bottom)=>({dataset:{sourceLine:String(line)},matches:()=>true,
    getBoundingClientRect:()=>({top,bottom})})
  const rows=[row(1,100,120),row(2,0,0),row(3,120,140),row(4,0,0),row(5,140,160)]
  const pane={getClientRects:()=>[1],getBoundingClientRect:()=>({top:125}),scrollLeft:7,
    firstElementChild:{classList:{contains:()=>false}},children:rows,classList:{contains:()=>true},
    querySelectorAll:()=>[rows[0],rows[2],rows[4]]}
  assert.deepEqual(visibleSourcePosition(pane),{line:3,scroll:[7,-5]})
}

const approved={id:'approved'}, candidate={id:'candidate'}
assert.equal(preferRtlEndpoint('child','parent','approved',[1,'a'],null),false)
assert.equal(preferRtlEndpoint('parent','parent','approved',[0,'a'],null),true)
assert.equal(preferRtlEndpoint('child','parent','proposed',[1,'a'],null),true)
assert.equal(preferRtlEndpoint('parent','parent','stale',[0,'a'],null),false)
assert.equal(preferRtlEndpoint('parent','parent','approved',[0,'a'],[0,'b']),true)
assert.equal(preferRtlEndpoint('parent','parent','approved',[0,'b'],[0,'a']),false)
assert.equal(preferRtlEndpoint('parent','parent','approved',[0,'a'],[0,'a']),false)
assert.equal(candidatePreviewOwner('rtl','REQ-B','REQ-A'),candidatePreviewOwner('rtl','REQ-A',null))
assert.notEqual(candidatePreviewOwner('rtl','REQ-B',null),candidatePreviewOwner('rtl','REQ-A',null))
assert.notEqual(candidatePreviewOwner('sva','REQ-A',null,'VP-A','CP-1'),
  candidatePreviewOwner('sva','REQ-A',null,'VP-A','CP-2'))
const mode=(impact,options={})=>rtlPreviewMode(impact,{follow:true,enabled:true,kind:'rtl',...options})
assert.deepEqual(mode({previewAnchor:candidate}),{hasCandidate:true,anchor:candidate,candidateShown:true})
assert.deepEqual(mode({followAnchor:approved,previewAnchor:candidate}),
  {hasCandidate:false,anchor:approved,candidateShown:false})
for(const options of [{enabled:false},{explicit:true},{kind:'sva'}])
  assert.equal(mode({previewAnchor:candidate},options).anchor,null)
assert.equal(mode({previewAnchor:candidate},{follow:false}).anchor,candidate)
assert.equal(mode({followAnchor:approved},{follow:false}).anchor,null)
const verification=(a,c,options={})=>verificationPreviewMode(a,c,{follow:true,enabled:true,...options})
assert.deepEqual(verification(null,candidate),{anchor:candidate,candidateShown:true,hasCandidate:true})
assert.deepEqual(verification(approved,candidate),{anchor:approved,candidateShown:false,hasCandidate:false})
assert.deepEqual(verification(null,candidate,{enabled:false}),{anchor:null,candidateShown:false,hasCandidate:true})
assert.equal(verification(null,candidate,{explicit:true}).anchor,null)
assert.equal(verification(null,candidate,{follow:false}).anchor,candidate)
assert.equal(verification(approved,candidate,{follow:false}).anchor,null)

const anchor=(line,start,end)=>({snapshot:{span:{startLine:line,startColumn:start,endLine:line,endColumn:end}}})
const before=buildHighlightIndex('A',[anchor(10,1,5),anchor(10,2,4),anchor(12,2,4)])
const after=buildHighlightIndex('A',[anchor(10,1,5),anchor(11,2,4),anchor(1000,1,3)])
assert.deepEqual([...changedHighlightRows(before,after,10,['abcdef','abcdef','abcdef'],null,visibleHighlights)],[11,12])
const far=buildHighlightIndex('A',[anchor(10,5000,5010)])
assert.deepEqual([...changedHighlightRows(undefined,far,10,['abc'],new Set([10]),visibleHighlights)],[10])
// Sparse line discovery must produce the same paint changes as a full scan.
const long={snapshot:{span:{startLine:3,startColumn:2,endLine:13,endColumn:4}}}
const sparse=buildHighlightIndex('A',[long,anchor(16,2,4),anchor(50,1,2)])
const packed=buildPackedHighlight('A',new Float64Array([5,1,8,3,15,2,15,4,80,1,80,2]))
for(const [a,b] of [[sparse,packed],[undefined,sparse],[packed,undefined]]){
  const candidates=highlightLinesInWindow(a,6,18)
  for(const line of highlightLinesInWindow(b,6,18))candidates.add(line)
  const rows=Array(13).fill('abcdef')
  const full=changedHighlightRows(a,b,6,rows,null,visibleHighlights)
  const partial=changedHighlightRows(a,b,6,rows,null,visibleHighlights,candidates)
  assert.deepEqual([...partial].sort((x,y)=>x-y),[...full].sort((x,y)=>x-y))
}

const jumpParams=new URLSearchParams({rev:'snap',file:'ART-RTL',sl:'3',sc:'2',el:'4',ec:'7'})
const lookup=id=>id==='ART-RTL'?{id,kind:'Artifact',artifactKind:'rtl',lines:10}:null
assert.deepEqual(restoreSourceJump(jumpParams,'snap',lookup).snapshot.span,
  {startLine:3,startColumn:2,endLine:4,endColumn:7})
assert.equal(restoreSourceJump(jumpParams,'older',lookup),null)
for(const [key,value] of [['file','../private'],['el','11'],['sc','0'],['sl','5'],['ec','NaN']]){
  const invalid=new URLSearchParams(jumpParams);invalid.set(key,value)
  assert.equal(restoreSourceJump(invalid,'snap',lookup),null)
}

assert.deepEqual(dirtyRowRuns([15,11,12,12,9,16,14,NaN],10,6),[[11,13],[14,16]])
assert.deepEqual(dirtyRowRuns([],10,6),[])

assert.equal(sourceColumnLength('甲😀乙 target位置'),12)
assert.equal(sourceColumnLength('abc'),3)
assert.equal(sourceColumnOffsets('甲乙abc'),null)
const offsets=sourceColumnOffsets('甲😀乙')
assert.deepEqual(offsets,[0,1,3,4])
assert.equal('甲😀乙'.slice(offsets[1],offsets[2]),'😀')
assert.deepEqual(sourceColumnOffsets('\ud800x'),[0,1,2])
for(const text of ['', '甲乙abc', '甲😀乙', '😀甲x\ud800z'.repeat(600)]){
  const expected=sourceColumnOffsets(text)||Array.from({length:text.length+1},(_,i)=>i)
  const columns=sourceColumns(text)
  assert.equal(columns.length,expected.length-1)
  for(let i=0;i<expected.length;i++){
    assert.equal(columns.offsetAt(i),expected[i])
    assert.equal(columns.columnAt(expected[i]),i)
    if(i+1<expected.length&&expected[i+1]-expected[i]===2)
      assert.equal(columns.columnAt(expected[i]+1),i)
  }
  for(let i=expected.length-1;i>=0;i-=17)assert.equal(columns.offsetAt(i),expected[i])
}
const span={startLine:9,startColumn:5002,endLine:9,endColumn:5004}
assert.deepEqual(linkedColumnExcerpt('甲😀乙丙',5001,span,9),['甲','😀乙','丙'])
const longSpan={startLine:9,startColumn:5001,endLine:9,endColumn:6200}
const chunk='😀'.repeat(4096)
assert.equal(linkedColumnPage(chunk,4977,longSpan,9).next,5489)
assert.equal(linkedColumnPage(chunk,5489,longSpan,9).previous,4977)
assert.equal(linkedColumnPage(chunk,6001,longSpan,9).next,null)
assert.equal(linkedColumnPage('甲😀乙',4977,longSpan,9).next,null)
assert.equal(linkedColumnPage(chunk,4977,{...longSpan,endLine:10,endColumn:1},9).next,5489)
const linkedMultiline={startLine:9,startColumn:5001,endLine:12,endColumn:1}
assert.equal(linkedSpanFirstColumn(linkedMultiline,9),4977)
assert.equal(linkedSpanFirstColumn(linkedMultiline,10),1)
assert.equal(linkedSpanLastLine(linkedMultiline),11)
assert.equal(linkedSpanLastLine({...linkedMultiline,endColumn:3}),12)
assert.equal(linkedColumnPage(chunk,513,linkedMultiline,10).previous,1)
assert.deepEqual(linkedColumnPage('甲😀乙',1,{...linkedMultiline,endLine:10,endColumn:3},10).parts,
  ['','甲😀','乙'])
assert.deepEqual(linkedColumnExcerpt('甲😀乙丙',5001,span,9,2),['甲','😀',''])
// A long source line must not be traversed beyond the requested excerpt.
const boundedText={*[Symbol.iterator](){yield '甲';yield '😀';yield '乙';throw Error('unbounded traversal')}}
assert.deepEqual(linkedColumnExcerpt(boundedText,5001,span,9,2),['甲','😀',''])

const bottoms=[12,24,76,88,112,400]
for(let top=-1;top<=401;top++) {
  const expected=bottoms.findIndex(bottom=>bottom>top)
  assert.equal(firstRowAfter(bottoms.length,i=>bottoms[i],top),expected)
}
let probes=0
assert.equal(firstRowAfter(1000000,i=>{probes++;return (i+1)*10},9999990),999999)
assert.ok(probes<=20)
assert.equal(firstRowAfter(0,()=>{throw Error()},0),-1)
assert.equal(reusableWindowRow(10,['a','b','c'],11,['b','c','d'],0),1)
assert.equal(reusableWindowRow(10,['a','b','c'],11,['b','c','d'],2),-1)
assert.equal(reusableWindowRow(10,['a','b','c'],9,['x','a','changed'],2),-1)
console.log('Source window: PASS')
import {spanTouchesLine} from '../viewer/features/spec-rtl/source-window.mjs'
const multiline={startLine:4,startColumn:8,endLine:7,endColumn:1}
for(const [line,expected] of [[3,false],[4,true],[5,true],[6,true],[7,false],[8,false]]){
  if(spanTouchesLine(multiline,line)!==expected)throw Error('Incorrect span intersection at '+line)
}
if(!spanTouchesLine({...multiline,endColumn:3},7))throw Error('Missing final partial line')

import {withPrimaryRange,includePrimaryPaint} from '../viewer/features/spec-rtl/source-window.mjs'
{
  const a={id:'A',valid:true}, b={id:'B',valid:true}, c={id:'C',valid:false}
  const approved=[a]
  assert.equal(withPrimaryRange(approved,a),approved)
  const selected=withPrimaryRange(approved,b)
  assert.deepEqual(selected,[b,a])
  assert.equal(withPrimaryRange(approved,b),selected)
  assert.equal(withPrimaryRange(approved,c),approved)
}
{
  const source=Array.from({length:100000},(_,i)=>({id:'A'+i,valid:true}))
  let reads=0
  const ranges=new Proxy(source,{get(target,key,receiver){
    if(typeof key==='string'&&/^\d+$/.test(key))reads++
    return Reflect.get(target,key,receiver)
  }})
  assert.equal(withPrimaryRange(ranges,source[99999]),ranges)
  assert.equal(reads,source.length)
  for(let i=0;i<100;i++)assert.equal(withPrimaryRange(ranges,source[99999-i]),ranges)
  assert.equal(reads,source.length)
  const extra={id:'EXTRA',valid:true}
  const selected=withPrimaryRange(ranges,extra)
  assert.equal(selected.length,source.length+1)
  assert.equal(withPrimaryRange(ranges,extra),selected)
  assert.equal(withPrimaryRange(ranges,{id:'OTHER',valid:true})[0].id,'OTHER')
  assert.notEqual(withPrimaryRange(ranges,extra),selected)
}
{
  const approved=[{id:'APPROVED',valid:true}], owners=new WeakMap([[approved,'ia:REQ']])
  const span={startLine:4,startColumn:2,endLine:5,endColumn:1}
  const proposal={id:'PROPOSED',valid:true,artifact:'RTL',snapshot:{span}}
  const selected=withPrimaryRange(approved,proposal,owners)
  assert.equal(owners.get(selected),'ia:REQ')
  const painted=[]
  includePrimaryPaint(painted,proposal,'RTL',4)
  includePrimaryPaint(painted,proposal,'RTL',4)
  includePrimaryPaint(painted,proposal,'RTL',5)
  includePrimaryPaint(painted,proposal,'OTHER',4)
  assert.deepEqual(painted,[span])
}

import {primaryPaintSpan} from '../viewer/features/spec-rtl/source-window.mjs'
{
  const span={startLine:2,startColumn:1,endLine:2,endColumn:4}
  const anchor={artifact:'A',snapshot:{span}}
  assert.equal(primaryPaintSpan(anchor,'A'),span)
  assert.equal(primaryPaintSpan(anchor,'B'),null)
}
