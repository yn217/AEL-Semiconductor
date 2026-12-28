import assert from 'node:assert/strict'
import * as c from '../viewer/features/spec-rtl/code-click.mjs'
const sp=(a,b,c2,d)=>({startLine:a,startColumn:b,endLine:c2,endColumn:d})
const A=[{id:'a2',revision:'r2',span:sp(3,1,3,5)},{id:'a1',revision:'r2',span:sp(3,1,5,2)},
  {id:'old',revision:'r1',span:sp(3,1,3,2)},{id:'bad',revision:'r2',span:sp(3,5,3,5)}]
assert.deepEqual(c.currentAnchors(A,'r2').map(a=>a.id),['a2','a1'])
assert.deepEqual(c.staleAnchors(A,'r2').map(a=>a.id),['old'])
assert.deepEqual(c.gutterCandidates(c.currentAnchors(A,'r2'),4).map(a=>a.id),['a1'])
assert.deepEqual(c.gutterCandidates(c.currentAnchors(A,'r2'),3).map(a=>a.id),['a1','a2'])
assert.deepEqual(c.gutterCandidates([],3),[])
assert.deepEqual(c.overlappingAnchors(A,sp(3,5,3,9)).anchors.map(a=>a.id),['a1'])
assert.equal(c.overlappingAnchors(A,sp(3,5,3,5)).ok,false)
assert.equal(c.overlappingAnchors(A,sp(9,1,9,3)).anchors.length,0)
assert.deepEqual(c.overlappingAnchors(A,sp(3,4,3,5)).anchors.map(a=>a.id),['a1','a2'])
assert.deepEqual(c.overlappingAnchors(A,sp(3,5,3,6)).anchors.map(a=>a.id),['a1'])
assert.equal(c.definitionOutcome(null).ok,false)
assert.match(c.definitionOutcome({span:sp(1,1,1,1)}).reason,/解決できません/)
assert.match(c.definitionOutcome({ambiguous:true}).reason,/未判定/)
assert.match(c.definitionOutcome({revision:'r1',span:sp(1,1,1,3)},{revision:'r2'}).reason,/版/)
const ok=c.definitionOutcome({name:'f',span:sp(2,1,2,4)},{artifact:'x'})
assert.ok(ok.ok&&ok.target.artifactId==='x'&&ok.target.kind==='definition')
const rec={instanceValue:'u0',parameterValue:'8',instancePath:'top.u0',name:'n'}
assert.deepEqual(Object.keys(c.visibleFields('L1',rec)),['name'])
assert.deepEqual(Object.keys(c.visibleFields('L2',rec)).sort(),['instancePath','name'])
assert.equal(Object.keys(c.visibleFields('L3',rec)).length,4)
const sc=[{id:1,name:'fifo',qualifiedName:'top.fifo',instancePath:'top.a'},{id:2,name:'fifo',qualifiedName:'top.fifo'}]
assert.deepEqual(c.scopeLabels(sc,'L3').map(s=>s.label),['top.fifo @ top.a','top.fifo @ 未判定'])
assert.equal(c.scopeLabels(sc,'L1')[0].label,'top.fifo')
const m=c.macroRelated({definition:{artifactId:'d',...sp(1,1,1,9)},invocations:[{artifactId:'u',...sp(5,1,5,4)}],expansion:{text:'x'}})
assert.deepEqual(m.map(e=>e.role),['definition','invocation','expansion'])
assert.ok(m.every(e=>!c.isEditableSource(e))&&m[2].derived)
assert.equal(c.isEditableSource({role:'expansion',editable:true}),false)
console.log('code click: PASS')
