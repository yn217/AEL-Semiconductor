import assert from 'node:assert/strict'
import {axisCells,structuredJudgment,truthTableView,sequenceCompare,verificationMatrix,renderJudgmentWorkbench}
  from '../viewer/features/judgment/judgment-workbench.mjs'

class El{constructor(t){this.tag=t;this.children=[];this.textContent='';this.attrs={};this.dataset={}}
  append(...c){this.children.push(...c)}replaceChildren(...c){this.children=c}setAttribute(k,v){this.attrs[k]=v}}
const doc={createElement:t=>new El(t)}
const walk=(e,f)=>{f(e);e.children.forEach(c=>walk(c,f))}
const texts=e=>{const a=[];walk(e,x=>x.textContent&&a.push(x.textContent));return a.join('\n')}

// axes: 9 independent, unknown gray, no overall
const cells=axisCells({specDefinition:'undefined'})
assert.equal(cells.length,9)
assert.equal(cells.find(c=>c.axis==='result').color,'gray')
assert.equal(cells.find(c=>c.axis==='result').text,'未確認')
assert.ok(!cells.some(c=>c.axis==='overall'))
// not_run never shows pass/fail; stale pass is not green
let r=axisCells({executionState:'not_run',result:'pass'}).find(c=>c.axis==='result')
assert.equal(r.color,'gray');assert.ok(!r.text.includes('pass'))
r=axisCells({executionState:'run',result:'pass',evidenceFreshness:'stale'}).find(c=>c.axis==='result')
assert.notEqual(r.color,'green')
assert.equal(axisCells({result:'bogus'}).find(c=>c.axis==='result').invalid,true)
assert.equal(axisCells(null).length,9)
for(const c of cells)assert.ok(c.icon&&c.text)

// AI judgment
const ai={conclusion:'c',reason:'r',evidence:['e'],counterEvidence:['x'],unconfirmed:['u'],nextAction:'n',
  rawAnswer:'RAW TEXT',executedAt:'2026-12-23T00:00:00Z',targetRevision:'rev1',source:'provider'}
const j=structuredJudgment(ai)
assert.equal(j.color,'purple');assert.ok(j.complete)
assert.notEqual(j.color,'green')
assert.deepEqual(structuredJudgment({...ai,rawAnswer:''}).missing,['rawAnswer'])
assert.equal(structuredJudgment(undefined).complete,false)
const ui=renderJudgmentWorkbench(doc,{aiJudgment:ai})
let hasDetails=false;walk(ui,e=>{if(e.tag==='details')hasDetails=true})
assert.ok(hasDetails);const aiText=texts(ui)
for(const s of ['結論: c','理由: r','反証','未確認','次の作業: n','rev1','provider','RAW TEXT','人間の確認待ち'])assert.ok(aiText.includes(s),s)
assert.ok(!aiText.includes('PASS'))
assert.ok(texts(renderJudgmentWorkbench(doc,{aiJudgment:{}})).includes('欠落項目'))

// truth table
const rows=[
  {id:'R0',inputs:{Full:0,RD:0,WR:0},spec:'保持',rtl:'保持',verdict:'match'},
  {id:'R7',inputs:{Full:1,RD:1,WR:1},spec:'',rtl:'Readのみ',verdict:'review',specRef:{a:1},aiJudgmentRef:'ai1'},
  {id:'R5',inputs:{Full:1,RD:0,WR:1},spec:'拒否',rtl:'受理',verdict:'mismatch'}]
let v=truthTableView(rows)
assert.equal(v.rows.length,3);assert.equal(v.problemCount,2)
assert.equal(v.rows[1].status,'spec_review');assert.equal(v.rows[1].spec,'未定義')
v=truthTableView(rows,{problemOnly:true,selectedId:'R7'})
assert.deepEqual(v.rows.map(x=>x.id),['R7','R5'])
assert.equal(v.detail.condition,'Full=1 RD=1 WR=1')
assert.equal(v.detail.specExpectation,'未定義');assert.notEqual(v.detail.specExpectation,'Readのみ')
assert.ok(v.detail.note.includes('仕様レビュー'))
assert.deepEqual(v.detail.links.spec,{a:1});assert.equal(v.detail.links.pattern,null)
assert.equal(truthTableView(rows,{selectedId:'nope'}).detail,null)
assert.equal(truthTableView(null).total,0)
assert.equal(truthTableView([{id:'unknown',spec:'保持',rtl:'保持'}]).rows[0].status,'review')
assert.equal(axisCells({executionState:'not_run'}).find(c=>c.axis==='executionState').text,'未実行')
assert.equal(axisCells({specDefinition:'contradictory'}).find(c=>c.axis==='specDefinition').text,'矛盾')
assert.notEqual(axisCells({result:'pass'}).find(c=>c.axis==='result').color,'green')
assert.equal(axisCells({executionState:'run',evidenceFreshness:'current',result:'pass'}).find(c=>c.axis==='result').color,'green')

// Select and filter actual rows, then navigate only to the selected row's references.
let target=null
const truth=renderJudgmentWorkbench(doc,{truthTable:{rows},onNavigate:x=>{target=x}})
const find=(el,p)=>{if(p(el))return el;for(const c of el.children){const r=find(c,p);if(r)return r}return null}
find(truth,e=>e.textContent==='問題のみ').onclick()
assert.equal(find(truth,e=>e.dataset.row==='R0'),null)
find(truth,e=>e.dataset.row==='R7').onclick()
find(truth,e=>e.tag==='button'&&e.textContent.startsWith('spec:')).onclick()
assert.deepEqual(target,{kind:'spec',ref:{a:1}})

// sequence
const seq=sequenceCompare([{name:'Full',expected:[0,0,1,1,1],actual:[0,0,0,1,1],specRef:{s:'4.2'},sampleAt:'posedge'},
  {name:'X',expected:null,actual:[1]}])
assert.deepEqual(seq[0].cycles.filter(c=>c.state==='mismatch').map(c=>c.cycle),['C2'])
assert.ok(seq[0].hasMismatch);assert.equal(seq[1].cycles[0].state,'no_expectation')
assert.equal(sequenceCompare([{name:'s',expected:[1,1],actual:[1]}])[0].cycles[1].state,'not_measured')
assert.equal(sequenceCompare([{expected:[1],actual:[1],expectedDomain:'A',actualDomain:'B'}])[0].cycles[0].state,'incompatible_domain')
assert.equal(sequenceCompare([{expected:[1],actual:['1']}])[0].cycles[0].state,'mismatch')
const seqText=texts(renderJudgmentWorkbench(doc,{sequence:[{name:'Full',expected:[0,1],actual:[0,0]}]}))
assert.ok(seqText.includes('C1 期待 1 実測 0 ✖不一致'));assert.ok(seqText.includes('根拠仕様リンクなし'))

// matrix
const m=verificationMatrix([{requirement:'Empty',cells:{spec:'confirmed',result:{state:'mismatch',compare:{view:'compare',id:'REQ-4'}},
  cp:'not_run',vp:'undefined',rtl:'na'}}])
const byCol=Object.fromEntries(m[0].cells.map(c=>[c.column,c]))
assert.equal(byCol.result.compare.id,'REQ-4');assert.equal(byCol.cp.label,'未実行')
assert.equal(byCol.vp.label,'未定義');assert.equal(byCol.rtl.label,'対象外')
assert.ok(byCol.cp.problem&&!byCol.rtl.problem&&!byCol.spec.problem)
assert.equal(byCol.cp.color,'gray');assert.notEqual(byCol.cp.mark,'○')
assert.equal(verificationMatrix([{requirement:'a',cells:{spec:'weird'}}])[0].cells[0].state,'unconfirmed')
let nav=null;const mt=renderJudgmentWorkbench(doc,{matrix:[{requirement:'E',cells:{result:{state:'mismatch',compare:{id:'REQ-4'}}}}],onNavigate:x=>{nav=x}})
walk(mt,e=>{if(e.tag==='button')e.onclick()})
assert.equal(nav.id,'REQ-4')
console.log('judgment workbench: PASS')
