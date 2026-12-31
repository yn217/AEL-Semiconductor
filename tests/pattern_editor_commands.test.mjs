import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createCommandRegistry} from '../viewer/state/command-registry.mjs'
import {createEditorSession,createEditorFromCase,registerPatternEditorCommands,buildReviewModel,diffPatterns,relatedObligations,validateEditorSession,setEditorTypedField,deletionImpact}
  from '../viewer/features/verification-plan/pattern-editor-commands.mjs'

const pattern=JSON.parse(readFileSync(new URL('../examples/sync_fifo/.sael/patterns/VP-FIFO-003-01.json',import.meta.url),'utf8'))
const setup=(opts)=>{
  const s=createEditorSession(pattern,{revision:1,origin:{caseId:'C',expectationId:'E',sourceRefs:['ANC-1']}})
  const r=createCommandRegistry()
  registerPatternEditorCommands(r,s,opts)
  return {s,r}
}
const ids=(s,l)=>s.draft[l].map(x=>x.id)

// Deleting an issued row never makes its ID available again within the draft.
{
  const {s,r}=setup()
  s.selected={kind:'checkpoint',id:'CP-01'}
  const a=await r.run('pattern.row.duplicate')
  const old=a.result.id
  assert.equal((await r.run('pattern.row.delete')).result.ok,true)
  s.selected={kind:'checkpoint',id:'CP-01'}
  const b=await r.run('pattern.row.duplicate')
  assert.notEqual(b.result.id,old)
}

// availability without selection
{
  const {s,r}=setup()
  assert.equal((await r.run('pattern.row.duplicate')).status,'disabled')
  assert.equal((await r.run('pattern.row.delete')).status,'disabled')
  assert.equal((await r.run('pattern.row.obligations')).status,'disabled')
  // add step with no selection
  const a=await r.run('pattern.row.add')
  assert.equal(a.result.ok,true)
  assert.deepEqual(ids(s,'stimulus'),['ST-01','ST-02'])
  assert.deepEqual(s.selected,{kind:'step',id:'ST-02'})
}

// move boundary, duplicate, move keeps ids
{
  const {s,r}=setup()
  const before=ids(s,'expected')
  s.selected={kind:'checkpoint',id:before[0]}
  assert.equal((await r.run('pattern.row.move-up')).status,'disabled')
  assert.equal((await r.run('pattern.row.move-down')).result.ok,true)
  assert.deepEqual(ids(s,'expected').slice().sort(),before.slice().sort())
  assert.notDeepEqual(ids(s,'expected'),before)
  s.selected={kind:'checkpoint',id:before[before.length-1]}
  const last=ids(s,'expected').length-1
  s.selected={kind:'checkpoint',id:ids(s,'expected')[last]}
  assert.equal((await r.run('pattern.row.move-down')).status,'disabled')
  const d=await r.run('pattern.row.duplicate')
  assert.ok(!before.includes(d.result.id))
  assert.equal(s.selected.id,d.result.id)
}

// delete refused while referenced; allowed after dependents go; external refs block
{
  const {s,r}=setup({external:[['Trace','TR-1','CP-02']]})
  s.selected={kind:'step',id:'ST-01'}
  const x=await r.run('pattern.row.delete')
  assert.equal(x.result.ok,false);assert.equal(x.result.reason,'referenced')
  assert.deepEqual(ids(s,'stimulus'),['ST-01'])
  s.selected={kind:'checkpoint',id:'CP-02'}
  assert.equal((await r.run('pattern.row.delete')).result.reason,'referenced')
  s.selected={kind:'checkpoint',id:'CP-01'}
  assert.equal((await r.run('pattern.row.delete')).result.ok,true)
  assert.equal(s.selected,null)
}

// add checkpoint: TBD expected, requires an existing step
{
  const {s,r}=setup()
  s.selected={kind:'step',id:'ST-01'}
  s.draft.expected=s.draft.expected.slice(0,1)
  s.selected={kind:'checkpoint',id:'CP-01'}
  const a=await r.run('pattern.row.add')
  const cp=s.draft.expected.find(c=>c.id===a.result.id)
  assert.equal(cp.expected,undefined);assert.deepEqual(s.tbd[cp.id],['expected']);assert.equal(cp.stimulusRef,'ST-01')
  s.draft.expected.find(c=>c.id==='CP-01').stimulusRef='ST-99'
  s.selected={kind:'checkpoint',id:'CP-01'}
  assert.equal((await r.run('pattern.row.add')).result.reason,'stimulus-required')
}

// obligation display: unknown stays unknown
{
  const {s,r}=setup({obligations:{'OB-003-01-02':{requirementId:'REQ-9'}}})
  s.selected={kind:'checkpoint',id:'CP-02'}
  const o=(await r.run('pattern.row.obligations')).result.obligations
  assert.deepEqual(o,[{checkpoint:'CP-02',obligation:'OB-003-01-02',requirementId:'REQ-9',status:'known'}])
  assert.equal(relatedObligations(s,{kind:'checkpoint',id:'CP-01'},{})[0].status,'unknown')
  s.selected={kind:'step',id:'ST-01'}
  assert.equal(relatedObligations(s,s.selected,{}).length,s.draft.expected.length)
}

// review + diff
{
  const {s,r}=setup()
  assert.deepEqual(buildReviewModel(s).diff,[])
  s.selected={kind:'checkpoint',id:'CP-01'}
  await r.run('pattern.row.move-down')
  s.draft.expected.find(c=>c.id==='CP-03').expected='X'
  const dup=(await r.run('pattern.row.duplicate')).result.id
  s.selected={kind:'step',id:'ST-01'}
  const rev=buildReviewModel(s)
  assert.ok(rev.diff.some(d=>d.id===dup&&d.change==='added'))
  assert.ok(rev.diff.some(d=>d.id==='CP-03'&&d.change==='changed'&&d.fields.includes('expected')))
  assert.ok(rev.diff.some(d=>d.id==='CP-01'&&d.change==='moved'))
  assert.deepEqual(rev.source,{refs:['ANC-1'],state:'known'})
  assert.equal(rev.stimulus.length,1)
  assert.equal(rev.checkpoints[0].rationale[0].status,'unknown')
  assert.equal(createEditorSession(pattern) && buildReviewModel(createEditorSession(pattern)).source.state,'unknown')
  assert.deepEqual(diffPatterns({stimulus:[{id:'a'}],expected:[]},{stimulus:[],expected:[]}),[{list:'stimulus',id:'a',change:'removed'}])
  assert.throws(()=>createEditorSession({kind:'X'}))
}
console.log('pattern editor commands: PASS')

// Core issuance, separate draft metadata, and explicit reference validation.
{
  const s=createEditorFromCase(pattern,{caseId:'CASE-1',expectationId:'EXP-1',sourceRefs:['ANC-1']})
  assert.deepEqual(s.origin,{caseId:'CASE-1',expectationId:'EXP-1',sourceRefs:['ANC-1']})
  assert.throws(()=>createEditorFromCase(pattern,{caseId:'CASE-1'}))
  const r=createCommandRegistry(),issued=[]
  registerPatternEditorCommands(r,s,{issueCoreId:async(kind,used)=>{issued.push([kind,used]);return 'CP-99'}})
  s.selected={kind:'step',id:'ST-01'}
  const added=await r.run('pattern.checkpoint.add')
  assert.equal(added.result.id,'CP-99');assert.equal(issued[0][0],'expected')
  assert.equal(s.draft.expected.at(-1).expected,undefined)
  assert.ok(validateEditorSession(s,{revision:2,obligations:{},requirements:new Set()}).some(d=>d.ruleId==='REV-001'))
  assert.ok(validateEditorSession(s,{revision:1,obligations:{},requirements:new Set()}).some(d=>d.ruleId==='EXPECTED-TBD'))
  setEditorTypedField(s,'reset',{freeText:'active low'})
  setEditorTypedField(s,'domain',{typed:{clock:'clk'}})
  assert.equal(s.typedFields.reset.mode,'free');assert.equal(s.typedFields.domain.mode,'typed')
  assert.throws(()=>setEditorTypedField(s,'post',{freeText:'x',typed:{}}))
}

{
  const {s}=setup()
  const step=s.draft.stimulus[0].id
  const impact=deletionImpact(s,{kind:'step',id:step},[['Trace','TR-1',step]])
  assert.equal(impact.removable,false)
  assert.ok(impact.references.some(([kind,id])=>kind==='Trace'&&id==='TR-1'))
  assert.equal(deletionImpact(s,{kind:'checkpoint',id:'missing'}),null)
}
