import assert from 'node:assert/strict'
import {createRowGeometry,createTracePageCache,createSourceRowCache,traceGutterGeometry,sourceViewportBounds} from '../viewer/rendering/trace-edges.mjs'
{
  const bounds={left:0,right:400,top:10,bottom:210,width:400,height:200}
  assert.equal(sourceViewportBounds(bounds,null),bounds)
  assert.equal(sourceViewportBounds(bounds,{top:50,bottom:80}),bounds)
  assert.deepEqual(sourceViewportBounds(bounds,{top:10,bottom:42}),
    {left:0,right:400,top:42,bottom:210,width:400,height:168})
  assert.equal(sourceViewportBounds(bounds,{top:10,bottom:300}).height,0)
}
{
  const a={left:0,right:400},b={left:410,right:900}
  const source=[{x:100,y:40}],destination=[{x:700,y:80}]
  const side=traceGutterGeometry(source,destination,a,b,false,true)
  assert.deepEqual(side.endpoints,[[398,40],[412,80]])
  assert.deepEqual(side.paths,['M398 40 H405','M405 80 H412','M405 40 V80'])
  const swapped=traceGutterGeometry(source,destination,b,a,false,false)
  assert.deepEqual(swapped.endpoints,[[412,40],[398,80]])
  const stacked=traceGutterGeometry(source,destination,a,a,true,true)
  assert.deepEqual(stacked.endpoints,[[398,40],[398,80]])
  assert.equal(traceGutterGeometry(source,destination,b,a,false,true),null)
  const rails=[0,1,2].map(lane=>traceGutterGeometry(source,destination,a,b,false,true,lane,3))
  assert.deepEqual(rails.map(g=>g.paths[2]),['M401.5 40 V80','M405 40 V80','M408.5 40 V80'])
  const stackedRails=[0,1,2].map(lane=>traceGutterGeometry(source,destination,a,a,true,true,lane,3).paths[2])
  assert.deepEqual(stackedRails,['M398 40 V80','M393 40 V80','M388 40 V80'])
}
{
  const cache=createSourceRowCache(), window={}, other={}
  let queries=0, rows=[{dataset:{sourceArtifact:'A'}},{dataset:{sourceArtifact:'A'}},{dataset:{sourceArtifact:'B'}}]
  const pane={querySelectorAll(){queries++;return rows}}
  const first=cache.get(window,pane)
  for(let i=0;i<1000;i++)assert.equal(cache.get(window,pane),first)
  assert.equal(queries,1)
  assert.equal(first.groups.get('A').length,2)
  rows=rows.slice(1) // folding changes which mounted rows are visible
  cache.invalidate(window)
  assert.equal(cache.get(window,pane).groups.get('A').length,1)
  cache.get(other,pane)
  assert.equal(queries,3)
}
{
  const cache=createTracePageCache({maxEntries:2,maxBytes:200})
  cache.set('/snap-a/1',{groups:[1]})
  cache.set('/snap-a/2',{groups:[2]})
  assert.deepEqual(cache.get('/snap-a/1'),{groups:[1]})
  cache.set('/snap-b/1',{groups:[3]})
  assert.equal(cache.get('/snap-a/2'),undefined)
  assert.deepEqual(cache.get('/snap-a/1'),{groups:[1]})
  const page={toJSON(){throw Error('unexpected serialization')}}
  cache.set('/snap-c/1',page,20)
  assert.equal(cache.get('/snap-c/1'),page)
  cache.set('large',{text:'x'.repeat(200)})
  assert.equal(cache.get('large'),undefined)
  cache.clear()
  assert.equal(cache.get('/snap-a/1'),undefined)
  let requests=0
  for(let window=0;window<12;window++)for(let pixel=0;pixel<100;pixel++){
    const key='/snapshot/window/'+window
    if(!cache.get(key)){requests++;cache.set(key,{groups:[window]})}
  }
  // A two-entry cache deliberately evicts old windows, but each pixel reuses its window.
  assert.equal(requests,12)
}
{
  let reads=0
  const row={getBoundingClientRect(){return {top:++reads,bottom:reads+10}}}
  const measure=createRowGeometry()
  assert.equal(measure(row),measure(row))
  assert.equal(reads,1)
  assert.equal(createRowGeometry()(row).top,2)
}
import {traceEdges,candidateRanges,visibleSpanRow,visibleSpanElements,visibleLineWindow,visibleSourceLines,textSlice,sourceRangePoint,invalidateSourceRange,createTraceResolutionCache,groupTraceEndpoints,traceEndpointGroups,createTextColumnIndex,createTextGeometry,createTraceSourceIndex,sourceColumnForTextNode} from '../viewer/rendering/trace-edges.mjs'

const resolution=createTraceResolutionCache()
let resolutions=0
const resolve=()=>[++resolutions]
assert.deepEqual(resolution.get('spec:1-20/rtl:5-30',resolve),[1])
assert.deepEqual(resolution.get('spec:1-20/rtl:5-30',resolve),[1])
assert.deepEqual(resolution.get('spec:2-21/rtl:5-30',resolve),[2])
assert.deepEqual(resolution.get('spec:1-20/rtl:5-30',resolve),[1])
resolution.clear()
assert.deepEqual(resolution.get('spec:2-21/rtl:5-30',resolve),[3])
{
  const cache=createTraceResolutionCache(2)
  let n=0
  const build=()=>++n
  assert.equal(cache.get('a',build),1)
  assert.equal(cache.get('b',build),2)
  assert.equal(cache.get('a',build),1)
  assert.equal(cache.get('c',build),3)
  assert.equal(cache.get('b',build),4)
}

assert.deepEqual(textSlice('日😀abc',0,1,3),{from:1,to:4})
assert.deepEqual(textSlice('日😀abc',0,3,5),{from:4,to:6})
assert.deepEqual(textSlice('😀x',5,6,7),{from:2,to:3})
assert.equal(textSlice('abc',0,3,4),null)
for(const text of ['a😀日'.repeat(1000),'😀'.repeat(1024),'ascii'.repeat(300),'\ud800x'.repeat(400),
  'a'.repeat(255)+'😀'+'b'.repeat(255)+'😀'+'c'.repeat(256),
  '\ud800\ud800\udc00\udc00'.repeat(300)]){
  const index=createTextColumnIndex(text)
  assert.equal(index.length,[...text].length)
  let offset=0,column=0
  for(const ch of text){
    assert.equal(index.columnAt(offset),column)
    if(ch.length===2)assert.equal(index.columnAt(offset+1),column)
    offset+=ch.length;column++
  }
  assert.equal(index.columnAt(offset),column)
  for(const start of [0,17])for(const first of [0,1,255,256,257,511,999,3000,4000]){
    for(const size of [1,5,300])assert.deepEqual(index.slice(start,first,first+size),
      textSlice(text,start,first,first+size))
  }
}

// Markdown segments carry original code-point offsets even when syntax is hidden.
const textNode=(data,x,hidden=false)=>({data,x,hidden,parentElement:{closest:()=>false}})
const segments=[
  {dataset:{sourceStart:'0'},nodes:[textNode('**',0,true)]},
  {dataset:{sourceStart:'2'},nodes:[textNode('日😀x',10)]},
  {dataset:{sourceStart:'5'},nodes:[textNode('**',30,true)]}
]
globalThis.NodeFilter={SHOW_TEXT:4}
globalThis.MutationObserver=class {
  observe(){} disconnect(){} takeRecords(){return []}
}
globalThis.document={
  createTreeWalker(group){let i=0;return {nextNode:()=>group.nodes[i++]||null}},
  createRange(){return {setStart(n,i){this.n=n;this.a=i},setEnd(n,i){this.b=i},
    getClientRects(){return this.n.hidden?[]:[{left:this.n.x+this.a,right:this.n.x+this.b,
      top:10,bottom:20}]}}}
}
let scans=0
const row={dataset:{sourceLine:'1'},querySelectorAll:()=>{scans++;return segments}}
const bounds2={left:0,right:100,top:0,bottom:100}
assert.deepEqual(sourceRangePoint(row,{startLine:1,startColumn:4,endLine:1,endColumn:5},bounds2,'right'),
  {x:13,y:15})
assert.equal(sourceRangePoint(row,{startLine:1,startColumn:1,endLine:1,endColumn:3},bounds2,'left'),null)
assert.equal(scans,1,'mapped rows reuse the text index across draws')
assert.equal(invalidateSourceRange(row),true)
sourceRangePoint(row,{startLine:1,startColumn:4,endLine:1,endColumn:5},bounds2,'right')
assert.equal(scans,2,'changed rows rebuild the text index')
assert.deepEqual(sourceColumnForTextNode(row,segments[1].nodes[0],3),{column:5,length:7})
assert.equal(sourceColumnForTextNode(row,{},0),null)
assert.equal(scans,2,'caret lookup reuses the row index')

const originalRange=document.createRange
let measurements=0
document.createRange=()=>({selectNodeContents(node){this.node=node},
  getBoundingClientRect(){measurements++;return {left:this.node.x,right:this.node.x+1}}})
const measureText=createTextGeometry(), token={x:12}
assert.equal(measureText(token),measureText(token))
assert.equal(measurements,1,'overlapping endpoints share token geometry in one frame')
token.x=20
assert.equal(createTextGeometry()(token).left,20,'a new frame measures current layout')
assert.equal(measurements,2)
document.createRange=originalRange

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
const selectedGroups=traceEndpointGroups(impact,requirement,find,{artifact:'RTL',selectedTraces:new Set(['T3'])})
assert.deepEqual(selectedGroups.groups.map(g=>[g.trace,g.state]),[['T3','proposed']])
const grouped=groupTraceEndpoints(traceEdges(impact,requirement,find,{artifact:'RTL'}))
assert.equal(grouped.length,1)
assert.deepEqual([...grouped[0].sources.keys()],['S1','S2'])
assert.deepEqual([...grouped[0].destinations.keys()],['D1'])
const groupedVisible=traceEndpointGroups({targets:[
  {anchor:destinations[0],refs:[{t:{id:'T',reviewState:'approved'},node:requirement}]},
  {anchor:destinations[1],refs:[{t:{id:'T',reviewState:'approved'},node:requirement}]}
]},requirement,find,{artifact:'RTL'})
// The bounded link-bar preview may contain only unapproved references.
{
  const preview={t:{id:'DRAFT',reviewState:'draft'},node:requirement}
  const approved={t:{id:'APPROVED',reviewState:'approved'},node:requirement}
  const targets=[{anchor:destinations[0],refs:Array(20).fill(preview),renderRefs:[approved]}]
  const sourceIndex=createTraceSourceIndex(find)
  for(const index of [undefined,sourceIndex]){
    const result=traceEndpointGroups({targets},requirement,find,{artifact:'RTL',sourceIndex:index,
      destinationWindow:{first:12,last:12}})
    assert.equal(result.groups[0]?.trace,'APPROVED')
  }
  assert.equal(traceEdges({targets},requirement,find,{artifact:'RTL'})[0]?.trace,'APPROVED')
}
assert.equal(groupedVisible.overflow,false)
let geometryChecks=0
const filteredGeometry=traceEndpointGroups({targets:[
  {anchor:destinations[0],refs:[{t:{id:'P',reviewState:'proposed'},node:requirement}]},
  {anchor:destinations[1],refs:[{t:{id:'X',reviewState:'approved'},node:{id:'OTHER'}},
    {t:{id:'A',reviewState:'approved'},node:requirement},
    {t:{id:'B',reviewState:'approved'},node:requirement}]}
]},requirement,find,{artifact:'RTL',acceptDest:()=>{geometryChecks++;return true}})
assert.equal(geometryChecks,1,'measure only eligible destinations, once per target')
assert.equal(filteredGeometry.groups.length,2)
assert.deepEqual(groupedVisible.groups[0].sources.map(a=>a.id),['S1','S2'])
assert.deepEqual(groupedVisible.groups[0].destinations.map(a=>a.id),['D1','D2'])
assert.deepEqual(traceEdges(impact,requirement,find,{artifact:'RTL'}).map(e=>[e.source.id,e.dest.id]),
  [['S1','D1'],['S2','D1']])
assert.deepEqual(traceEdges(impact,requirement,find,{artifact:'RTL',onlyAnchor:'D2'}),[])
assert.equal(traceEdges(impact,requirement,find,{artifact:'RTL',onlyAnchor:'D2',includeProposed:true}).length,2)
assert.equal(traceEdges(impact,requirement,find,{artifact:'RTL'},1).length,1)
const manySources=Array.from({length:30},(_,i)=>anchor('S'+i,'SPEC',i+1))
const manyDest=Array.from({length:30},(_,i)=>anchor('D'+i,'RTL',i+1))
const manyDb=new Map([...manySources,...manyDest].map(a=>[a.id,a]))
const manyReq={id:'REQ',sourceAnchors:manySources.map(a=>a.id)}
// Once built, scrolling a large requirement must not resolve every anchor
// again. Long ranges and other artifacts must remain correctly indexed.
const indexedSources=Array.from({length:10000},(_,i)=>anchor('IS'+i,'SPEC',i+1,i===0?10000:i+1))
indexedSources.push(anchor('OTHER','OTHER',9000))
const indexedDb=new Map(indexedSources.map(a=>[a.id,a]))
const indexedOwner={id:'INDEXED',sourceAnchors:indexedSources.map(a=>a.id)}
let indexedReads=0
const sourceIndex=createTraceSourceIndex(id=>{indexedReads++;return indexedDb.get(id)})
assert.deepEqual([...sourceIndex(indexedOwner,'SPEC',{first:9000,last:9000})].map(a=>a.id),['IS0','IS8999'])
assert.equal(indexedReads,indexedSources.length)
indexedReads=0
assert.deepEqual([...sourceIndex(indexedOwner,'SPEC',{first:9001,last:9001})].map(a=>a.id),['IS0','IS9000'])
assert.deepEqual([...sourceIndex(indexedOwner,'OTHER',{first:9000,last:9000})].map(a=>a.id),['OTHER'])
assert.equal(indexedReads,0)
const manyImpact={targets:manyDest.map(a=>({anchor:a,refs:[{t:{id:'T'+a.id,reviewState:'approved'},node:manyReq}]}))}
assert.deepEqual(traceEdges(manyImpact,manyReq,id=>manyDb.get(id),{artifact:'RTL',
  acceptSource:a=>a.id==='S29',acceptDest:a=>a.id==='D29'}).map(e=>[e.source.id,e.dest.id]),[['S29','D29']])
const child={id:'CHILD',parent:'REQ',sourceAnchors:['S2']}, unrelated={id:'OTHER',parent:'OTHER'}
const family=new Map([...db,['CHILD',child],['OTHER',unrelated]])
const directLimited=traceEndpointGroups({targets:manyDest.slice(0,5).map((a,i)=>({
  anchor:a,refs:[{t:{id:'T'+i,reviewState:'approved'},node:manyReq}]
}))},manyReq,id=>manyDb.get(id),{artifact:'RTL',directOnly:true})
// Use a single source so the three-link limit, rather than the endpoint
// limit, determines the result.
const directThree=traceEndpointGroups({targets:manyDest.slice(0,5).map((a,i)=>({
  anchor:a,refs:[{t:{id:'T'+i,reviewState:'approved'},node:{id:'REQ',sourceAnchors:['S0']}}]
}))},{id:'REQ',sourceAnchors:['S0']},id=>manyDb.get(id),{artifact:'RTL',directOnly:true})
assert.equal(directThree.groups.length,3)
assert.equal(directThree.overflow,true)
{
  const childOwner={id:'CHILD',parent:'REQ',sourceAnchors:['S0']}
  const childTargets={targets:manyDest.slice(0,5).map((a,i)=>({
    anchor:a,refs:[{t:{id:'T'+i,reviewState:'approved'},node:childOwner}]
  }))}
  const lookup=id=>id==='CHILD'?childOwner:manyDb.get(id)
  const parent=traceEndpointGroups(childTargets,{id:'REQ',sourceAnchors:['S0']},lookup,{artifact:'RTL'})
  assert.equal(parent.groups.length,0,'child links stay in the list when the parent is selected')
  const children=traceEndpointGroups(childTargets,childOwner,lookup,{artifact:'RTL'})
  assert.equal(children.groups.length,3,'direct links of the selected child can be drawn')
  assert.equal(children.overflow,true)
}
assert.ok(directLimited.overflow)
const childImpact={targets:[{anchor:destinations[1],refs:[
  {t:{id:'TC',reviewState:'approved'},node:{id:'CHILD'}},
  {t:{id:'TO',reviewState:'approved'},node:{id:'OTHER'}}]}]}
assert.deepEqual(traceEdges(childImpact,requirement,id=>family.get(id),{artifact:'RTL'})
  .map(e=>[e.source.id,e.owner]),[['S2','CHILD']])
// The visible target may be well beyond the first relationship page.
const largeTargets=Array.from({length:10000},(_,i)=>({anchor:anchor('L'+i,'RTL',10000-i),
  refs:[{t:{id:'T'+i,reviewState:'approved'},node:requirement}]}))
largeTargets.push({anchor:anchor('LONG','RTL',1,9000),refs:[{t:{id:'TL',reviewState:'approved'},node:requirement}]})
let checked=0
const visible=traceEdges({targets:largeTargets},requirement,find,{artifact:'RTL',destinationWindow:{first:8999,last:9000},
  acceptDest:a=>{checked++;return a.snapshot.span.startLine<=9000&&a.snapshot.span.endLine>=8999}})
assert.deepEqual([...new Set(visible.map(e=>e.dest.id))],['L1000','L1001','LONG'])
assert.ok(checked<=3)
// Many unrelated links overlap the same line. Direct lookup should inspect
// only the selected owner's targets after the index is built.
let refReads=0
const overlapping=Array.from({length:10000},(_,i)=>({
  anchor:anchor('O'+i,'RTL',1),
  get refs(){refReads++;return [{t:{id:'T'+i,reviewState:'approved'},
    node:i===9999?manyReq:{id:'OTHER-'+i}}]}
}))
const directOptions={artifact:'RTL',directOnly:true,destinationWindow:{first:1,last:1}}
{
  const parent={id:'P',sourceAnchors:['SP']},child={id:'C',parent:'P',sourceAnchors:['SC']}
  const records=new Map([['P',parent],['C',child],['SP',anchor('SP','SPEC',1)],['SC',anchor('SC','SPEC',2)]])
  const target={anchor:anchor('CHILD','RTL',1),refs:[{t:{id:'TC',reviewState:'approved'},node:child}]}
  const options={...directOptions,onlyAnchor:'CHILD'}
  assert.equal(traceEndpointGroups({targets:[target]},parent,id=>records.get(id),options).groups.length,0,
    'Selecting a child target must not draw a direct parent connector')
  assert.equal(traceEndpointGroups({targets:[target]},child,id=>records.get(id),options).groups.length,1)
}
assert.equal(traceEndpointGroups({targets:overlapping},manyReq,id=>manyDb.get(id),directOptions).groups.length,1)
refReads=0
assert.equal(traceEndpointGroups({targets:overlapping},manyReq,id=>manyDb.get(id),directOptions).groups.length,1)
assert.equal(refReads,0)
checked=0
traceEdges({targets:largeTargets.slice(0,200)},requirement,find,{artifact:'RTL',
  destinationWindow:{first:9999,last:10000},acceptDest:()=>{checked++;return true}})
assert.equal(checked,2)
assert.ok(candidateRanges({targets:largeTargets.map(t=>({...t,refs:[{t:{reviewState:'proposed'}}]}))},'RTL')
  .some(a=>a.id==='L9999'))
const candidate=anchor('D3','RTL',30),other=anchor('D4','OTHER',40)
assert.deepEqual(candidateRanges({targets:[{anchor:candidate,anyProposed:true,
  refs:[{t:{reviewState:'approved'}}]}]},'RTL'),[candidate])
assert.deepEqual(candidateRanges({...impact,previewAnchor:destinations[1],targets:[
  ...impact.targets,{anchor:candidate,refs:[{t:{reviewState:'proposed'}}]},
  {anchor:other,refs:[{t:{reviewState:'proposed'}}]},
  {anchor:anchor('D5','RTL',50),refs:[{t:{reviewState:'stale'}}]}
]},'RTL').map(a=>a.id),['D2','D3'])
let reads=0
const rows=Array.from({length:100000},(_,i)=>({dataset:{sourceLine:String(i+1)},
  getBoundingClientRect(){reads++;return {top:i*10,bottom:i*10+10}}}))
const bounds={top:500000,bottom:500100,width:200,height:100}
{
  let lineReads=0
  const ordered=Array.from({length:100000},(_,i)=>({
    dataset:{get sourceLine(){lineReads++;return String(i+1)}},
    getBoundingClientRect(){return {top:i*10,bottom:i*10+10}}
  }))
  const all={top:0,bottom:1000000,width:200,height:1000000}
  const found=[...visibleSpanElements(ordered,{startLine:99990,endLine:99992},all)]
  assert.equal(found.length,3)
  assert.ok(lineReads<50,'Seek to the anchor without scanning the whole viewport')
  assert.equal([...visibleSpanElements(ordered,{startLine:99990,endLine:99992},bounds)].length,0)
}
assert.deepEqual(visibleSourceLines(rows,bounds),{first:50001,last:50010})
assert.ok(reads<50)
{
  let offset=0
  const wrapped=[{dataset:{sourceLine:'1'},matches:s=>s==='.raw',
    getBoundingClientRect:()=>({top:-offset,bottom:200-offset})}]
  const viewport={top:0,bottom:80,width:200,height:80}
  const before=visibleSourceLines(wrapped,viewport,undefined,true)
  offset=40
  const after=visibleSourceLines(wrapped,viewport,undefined,true)
  assert.deepEqual(before,{first:1,last:1,clips:[[1,0,120]]})
  assert.deepEqual(after,{first:1,last:1,clips:[[1,40,80]]})
  assert.deepEqual(visibleLineWindow(wrapped,1,1,viewport,192,true),after)
  assert.notDeepEqual(before,after,'Wrapped anchors must invalidate trace resolution on scroll')
  wrapped[0].matches=()=>false
  assert.deepEqual(visibleSourceLines(wrapped,viewport,undefined,true,true),after,
    'Clipped RTL rows can also change endpoint visibility without changing line numbers')
  assert.deepEqual(visibleLineWindow(wrapped,1,1,viewport,192,true),{first:1,last:1},
    'Server windows do not change for partially clipped non-wrapped rows')
}
reads=0
assert.deepEqual(visibleSpanRow(rows,{startLine:49999,endLine:50002},bounds),{y:500005})
assert.equal(visibleSpanRow(rows,{startLine:1,endLine:10},bounds),null)
assert.ok(reads<50)
reads=0
assert.deepEqual(visibleLineWindow(rows,1,100000,bounds),{first:50001,last:50010})
assert.ok(reads<50)
assert.deepEqual(visibleLineWindow(rows,1,100000,{...bounds,bottom:501000},3),{first:50001,last:50003})
assert.equal(visibleLineWindow(rows,1,100000,{...bounds,width:0}),null)
console.log('Trace edge geometry: PASS')
