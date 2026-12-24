// docs/69 acceptance checks (CODE-D02..D06, GUI-69-01/02). Expectations are derived from the spec text, not from module output.
// Prints one JSON line per check: {id, case, ok, detail}. Always exits 0; the Python runner decides pass/fail.
import assert from 'node:assert/strict'
import {codeToolbarModel,sourceLocationBarModel,stepAnchor,symbolPopupModel,focusRange} from '../viewer/features/spec-rtl/rtl-viewer.mjs'
import {currentAnchors,staleAnchors,gutterCandidates,overlappingAnchors,definitionOutcome,visibleFields,scopeLabels,macroRelated,isEditableSource} from '../viewer/features/spec-rtl/code-click.mjs'
import {createAnchorResolver} from '../viewer/features/spec-rtl/anchor-resolver.mjs'

const results=[]
async function check(id,name,fn){
  try{await fn();results.push({id,case:name,ok:true})}
  catch(e){results.push({id,case:name,ok:false,detail:String(e.message).split('\n')[0]})}
}
const span=(l1,c1,l2,c2)=>({startLine:l1,startColumn:c1,endLine:l2,endColumn:c2})

// CODE-D02: three non-contiguous anchors, next/previous in source order, wrapping.
const three=[{id:'A1',line:3},{id:'A2',line:40},{id:'A3',line:120}]
await check('CODE-D02','normal',()=>{
  assert.equal(stepAnchor(three,'A1',1),'A2')
  assert.equal(stepAnchor(three,'A2',1),'A3')
  assert.equal(stepAnchor(three,'A3',1),'A1')
  assert.equal(stepAnchor(three,'A2',-1),'A1')
  assert.equal(stepAnchor(three,'A1',-1),'A3')
  assert.equal(sourceLocationBarModel({line:40,column:5},three,'A2').anchorIndex,2)
})
await check('CODE-D02','fault',()=>{
  assert.equal(stepAnchor([],'A1',1),null)
  assert.equal(stepAnchor(three,'A1',0),null)
  assert.equal(stepAnchor(three,'A1',2),null)
  assert.equal(sourceLocationBarModel({line:0,column:1},three,'NOPE').anchorIndex,null)
  assert.equal(sourceLocationBarModel({line:0,column:1},three,'NOPE').line,null)
})

// CODE-D03: fold中のreveal. No pure seam is exported: reveal is private to setupSvFolding.
await check('CODE-D03','normal',async()=>{
  const mod=await import('../viewer/rendering/sv-folding.mjs')
  assert.equal(typeof mod.revealFoldedLine,'function','sv-folding.mjs exports no reveal function')
  const ranges=new Map([[10,30],[12,20],[40,50]])
  assert.deepEqual(mod.revealFoldedLine(ranges,25),[10],'only the fold containing the target opens')
  assert.deepEqual([...ranges.keys()],[12,40])
})
await check('CODE-D03','fault',async()=>{
  const mod=await import('../viewer/rendering/sv-folding.mjs')
  const ranges=new Map([[10,30]])
  for(const bad of [0,-1,NaN,1.5,'12',null,999])assert.deepEqual(mod.revealFoldedLine(ranges,bad),[],'invalid or unfolded line must not unfold: '+bad)
  assert.deepEqual(mod.revealFoldedLine(ranges,10),[],'fold header is already visible')
  assert.equal(ranges.size,1)
})

// CODE-D04: below L3 no instance/parameter-resolved values.
await check('CODE-D04','normal',()=>{
  const rec={name:'u_fifo',instancePath:'top.u_fifo',instanceValue:'x',parameterValue:'DEPTH=8',span:span(1,1,1,5)}
  const l1=visibleFields('L1',rec)
  assert.ok(!('instanceValue' in l1)&&!('parameterValue' in l1)&&!('instancePath' in l1))
  assert.deepEqual(l1.span,rec.span)
  assert.equal(codeToolbarModel({level:'L1'}).instanceValuesAllowed,false)
  const defs=[{qualifiedName:'top.fifo',instancePath:'top.u_fifo',span:span(1,1,1,5)}]
  assert.equal(symbolPopupModel({name:'fifo',definitions:defs},{level:'L1'}).instancePath,null)
  assert.equal(symbolPopupModel({name:'fifo',definitions:defs},{level:'L1'}).definitions[0].instancePath,null)
  assert.equal(scopeLabels([{id:1,name:'y',instancePath:'top.u'}],'L1')[0].instancePath,null)
})
await check('CODE-D04','fault',()=>{
  const rec={instancePath:'top.u',instanceValue:'x',parameterValue:'P=1'}
  assert.deepEqual(visibleFields('L3',rec),rec)
  assert.equal(codeToolbarModel({level:'L3'}).instanceValuesAllowed,true)
  assert.equal(codeToolbarModel({}).instanceValuesAllowed,false)
  assert.equal(codeToolbarModel({level:'L9'}).level,null)
})

// CODE-D05: macro definition / invocation / expansion are distinct source positions.
await check('CODE-D05','normal',()=>{
  const macro={definition:{artifactId:'A',...span(2,1,2,30)},
    invocations:[{artifactId:'A',...span(10,5,10,12)},{artifactId:'A',...span(20,5,20,12)}],
    expansion:{text:'a & b'}}
  const e=macroRelated(macro)
  assert.deepEqual(e.map(x=>x.role),['definition','invocation','invocation','expansion'])
  const spans=e.filter(x=>x.span).map(x=>JSON.stringify([x.span.startLine,x.span.startColumn]))
  assert.equal(new Set(spans).size,3)
  const exp=e.find(x=>x.role==='expansion')
  assert.equal(exp.editable,false);assert.equal(isEditableSource(exp),false)
  assert.equal(exp.span,undefined,'expansion must not claim an original source span')
})
await check('CODE-D05','fault',()=>{
  const exp=macroRelated({expansion:{text:'x',editable:true}}).find(x=>x.role==='expansion')
  assert.equal(isEditableSource(exp),false)
  assert.equal(isEditableSource({role:'expansion',editable:true}),false)
  assert.equal(macroRelated({}).length,0)
})

// CODE-D06: unresolved span must not jump anywhere.
const target={artifactId:'A',span:span(5,1,5,4),name:'y',revision:'r1'}
await check('CODE-D06','normal',()=>{
  const r=definitionOutcome(target,{revision:'r1',artifact:'A'})
  assert.equal(r.ok,true);assert.deepEqual(r.target.span,target.span)
})
await check('CODE-D06','fault',()=>{
  const bad=[null,{...target,span:null},{...target,span:span(0,1,1,2)},{...target,span:span(5,4,5,4)},
    {...target,span:span(6,1,5,2)},{...target,span:{startLine:'5',startColumn:1,endLine:5,endColumn:2}},
    {...target,revision:'r0'},{ambiguous:true},{candidates:[target,target]}]
  for(const b of bad){const r=definitionOutcome(b,{revision:'r1',artifact:'A'});assert.equal(r.ok,false);assert.ok(r.reason);assert.equal(r.target,undefined)}
  assert.equal(overlappingAnchors([{id:1,span:span(1,1,3,1)}],span(2,5,2,5)).ok,false)
  assert.deepEqual(gutterCandidates([{id:1,span:span(0,0,0,0)}],1),[])
  assert.equal(focusRange('f',{startLine:5,endLine:999},10).diagnostic,'invalid-range')
})

// GUI-69-01: same-named scopes stay distinguishable.
await check('GUI-69-01','normal',()=>{
  const l=scopeLabels([{id:1,name:'y',qualifiedName:'top.a.y',instancePath:'top.u0'},
    {id:2,name:'y',qualifiedName:'top.b.y',instancePath:'top.u1'}],'L3')
  assert.notEqual(l[0].label,l[1].label)
  assert.ok(l[0].label.includes('top.a.y')&&l[0].label.includes('top.u0'))
})
await check('GUI-69-01','fault',()=>{
  const l=scopeLabels([{id:1,name:'y',qualifiedName:'m.y',instancePath:'top.u0'},
    {id:2,name:'y',qualifiedName:'m.y',instancePath:'top.u1'}],'L3')
  assert.notEqual(l[0].label,l[1].label,'same qualified name must be separated by instance path')
  const un=scopeLabels([{id:1,name:'y'},{id:2,name:'y'}],'L3')
  assert.ok(un.every(x=>x.label.includes('未判定')),'no instance path: must show unresolved, not guess')
})

// GUI-69-02: version change / delayed response must not display stale data.
await check('GUI-69-02','normal',()=>{
  const a=[{id:1,revision:'r2',span:span(1,1,1,2)},{id:2,revision:'r1',span:span(1,1,1,2)}]
  assert.deepEqual(currentAnchors(a,'r2').map(x=>x.id),[1])
  assert.deepEqual(staleAnchors(a,'r2').map(x=>x.id),[2])
})
await check('GUI-69-02','fault',async()=>{
  let revision=1,release
  const data={1:{valid:true,rev:1},2:{valid:true,rev:2}}
  const ids=['x']
  const read=createAnchorResolver({lookup:()=>data[revision],revision:()=>revision,
    yieldControl:()=>new Promise(r=>{release=r}),onReady:()=>{}})
  const old=read(ids,()=>true)
  revision=2
  release();await new Promise(r=>setTimeout(r,5))
  const fresh=read(ids,()=>true)
  assert.notEqual(fresh,old,'a new revision must not reuse the old resolution')
  assert.ok(fresh.ranges.every(r=>r.rev===2),'old-revision ranges shown after revision change')
  assert.equal(old.canceled,true)
})

for(const r of results)console.log(JSON.stringify(r))
