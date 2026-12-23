import test from 'node:test'
import assert from 'node:assert/strict'
import {createSpecEditor,mountSpecEditor} from '../viewer/features/spec-rtl/spec-editor.mjs'

class El{constructor(t){this.tag=t;this.children=[];this.dataset={};this.attrs={};this.textContent='';this.handlers={}}
  addEventListener(n,f){this.handlers[n]=f} click(){this.handlers.click?.()}
  append(...c){this.children.push(...c)} replaceChildren(...c){this.children=c} setAttribute(k,v){this.attrs[k]=v}
  all(){return this.children.flatMap(c=>[c,...c.all()])}}
const doc={createElement:t=>new El(t)}
const els=[
  {id:'c1',kind:'table_cell',text:'a1',sourceMap:{resolved:true,byteSpan:{start:0,end:2}}},
  {id:'c2',kind:'table_cell',text:'a2',sourceMap:{resolved:false,byteSpan:{start:3,end:5}}},
  {id:'c3',kind:'table_cell',text:'a3',sourceMap:{resolved:true,byteSpan:{start:5,end:5}}}
]
const mk=edit=>{
  const editor=createSpecEditor({draftId:'d',artifactId:'a',baseSnapshotId:'s',baseDigest:'x'})
  if(edit)editor.startEdit()
  const host=new El('div')
  const v=mountSpecEditor(doc,host,{editor,elements:els,snapshotId:'S1',rightKind:'rtl',rightText:'module m;',
    newOp:sel=>({id:'n1',kind:'insert_after',range:{start:sel.sourceMap.byteSpan.end,end:sel.sourceMap.byteSpan.end},replacement:'x'})})
  return {editor,host,v,q:f=>host.all().filter(f)}
}

test('read only: no toolbar, left source and right pane, no inspector, elements not editable',()=>{
  const {q}=mk(false)
  assert.equal(q(n=>n.dataset.action).length,0)
  assert.equal(q(n=>n.dataset.pane==='left').length,1)
  assert.equal(q(n=>n.dataset.pane==='right')[0].textContent,'module m;')
  assert.ok(!q(n=>n.attrs.role==='complementary'||n.tag==='aside').length)
  assert.ok(q(n=>n.dataset.elementId).every(n=>n.dataset.editable==='false'&&n.dataset.reason==='read_only'))
})
test('editing: six toolbar buttons operate the real editor',()=>{
  const {editor,v,q}=mk(true)
  assert.deepEqual(q(n=>n.dataset.action).map(n=>n.dataset.action),['add','delete','undo','redo','validate','diff'])
  v.select('table_cell','gutter','c1')
  const press=a=>q(n=>n.dataset.action===a)[0].click()
  press('add');assert.equal(editor.draft.operations.length,1)
  press('undo');assert.equal(editor.draft.operations.length,0)
  press('redo');assert.equal(editor.draft.operations.length,1)
  press('diff');assert.equal(q(n=>n.dataset.pane==='right')[0].dataset.kind,'diff')
  assert.match(q(n=>n.dataset.pane==='right')[0].textContent,/アンカー: "unknown"/)
})
test('unresolved or empty byte span cannot be edited; selection source enforced',()=>{
  const {editor,v}=mk(true)
  assert.equal(v.select('table_cell','navigator','c1').reason,'wrong_source')
  assert.equal(v.select('chapter','navigator','ch1').accepted,true)
  v.select('table_cell','gutter','c2');v.action('delete')
  assert.equal(editor.draft.operations.length,0);assert.match(v.error,/編集可能/)
  v.select('table_cell','gutter','c3');v.action('delete')
  assert.equal(editor.draft.operations.length,0)
})
test('unknown right kind and missing diff shown as unknown',()=>{
  const editor=createSpecEditor({draftId:'d',artifactId:'a',baseSnapshotId:'s',baseDigest:'x'})
  const host=new El('div')
  mountSpecEditor(doc,host,{editor,rightKind:'bogus'})
  assert.equal(host.all().find(n=>n.dataset.pane==='right').textContent,'unknown')
})
