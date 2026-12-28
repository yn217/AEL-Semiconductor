import test from 'node:test'
import assert from 'node:assert/strict'
import {createSpecEditor,mountSpecEditor,mapSourceElements} from '../viewer/features/spec-rtl/spec-editor.mjs'

class El{constructor(t){this.tag=t;this.children=[];this.dataset={};this.attrs={};this.style={};this.textContent='';this.handlers={}}
  addEventListener(n,f){this.handlers[n]=f} click(){this.handlers.click?.()}
  append(...c){this.children.push(...c)} replaceChildren(...c){this.children=c} setAttribute(k,v){this.attrs[k]=v}
  all(){return this.children.flatMap(c=>[c,...c.all()])}}
const doc={createElement:t=>new El(t)}

test('UTF-8 source mapping preserves gaps and rejects split characters',()=>{
  const mapped=mapSourceElements('日本 A',[{id:'ok',sourceMap:{resolved:true,byteSpan:{start:3,end:6}}},
    {id:'bad',sourceMap:{resolved:true,byteSpan:{start:1,end:3}}}])
  assert.equal(mapped.elements[1].sourceMap.resolved,false)
  assert.equal(mapped.segments.map(s=>s.text).join(''),'日本 A')
  assert.equal(mapped.segments.find(s=>s.element)?.text,'本')
})
const els=[
  {id:'c1',kind:'table_cell',text:'a1',sourceMap:{resolved:true,byteSpan:{start:0,end:2},anchorRef:'A1',digest:'a'.repeat(64)}},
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
  assert.equal(q(n=>'anchors' in n.dataset)[0].textContent,'アンカー: unknown')
  assert.equal(q(n=>'old' in n.dataset)[0].textContent,'旧: a1')
  assert.equal(q(n=>'candidate' in n.dataset)[0].textContent,'候補: x')
  press('undo');assert.equal(q(n=>'candidate' in n.dataset).length,0)
  press('redo');assert.equal(q(n=>'candidate' in n.dataset)[0].textContent,'候補: x')
})
test('diff DOM shows old, candidate and impact lists',()=>{
  const editor=createSpecEditor({draftId:'d',artifactId:'a',baseSnapshotId:'s',baseDigest:'x'});editor.startEdit()
  const host=new El('div')
  const v=mountSpecEditor(doc,host,{editor,elements:els,snapshotId:'S1',impact:{requirements:['R1','R2'],anchors:[],patterns:['P1']},
    newOp:sel=>({id:'n1',kind:'insert_after',range:{start:2,end:2},replacement:'x'})})
  v.select('table_cell','gutter','c1');v.action('add');v.action('diff')
  const t=n=>host.all().find(x=>n in x.dataset).textContent
  assert.equal(t('requirements'),'要求: R1, R2');assert.equal(t('anchors'),'アンカー: なし');assert.equal(t('patterns'),'パタン: P1')
})
test('digest change shows three-way, no auto merge; same digest shows plain diff',()=>{
  const mkm=cd=>{
    const editor=createSpecEditor({draftId:'d',artifactId:'a',baseSnapshotId:'s',baseDigest:'x'});editor.startEdit()
    const host=new El('div')
    const v=mountSpecEditor(doc,host,{editor,elements:els,snapshotId:'S1',currentDigest:cd,baseText:'旧',currentText:'新原本',
      newOp:()=>({id:'n1',kind:'insert_after',range:{start:2,end:2},replacement:'候補'})})
    v.select('table_cell','gutter','c1');v.action('add');v.action('diff')
    return {editor,host,right:host.all().find(n=>n.dataset.pane==='right')}
  }
  const a=mkm('y')
  assert.equal(a.right.dataset.kind,'merge');assert.equal(a.right.dataset.autoMerge,'false')
  const t=n=>a.host.all().find(x=>n in x.dataset).textContent
  assert.equal(t('base'),'旧版: 旧');assert.equal(t('theirs'),'現行原本: 新原本');assert.equal(t('mine'),'自分の候補: 候補')
  assert.equal(a.editor.draft.operations.length,1)
  assert.equal(mkm('x').right.dataset.kind,'diff')
  assert.equal(mkm(undefined).right.dataset.kind,'diff')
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

test('changed source diff includes the complete draft without merging',()=>{
  const editor=createSpecEditor({draftId:'draft:1',artifactId:'A',baseSnapshotId:'S',baseDigest:'a'.repeat(64)})
  editor.startEdit()
  editor.apply({id:'draft:1',kind:'replace_span',range:{start:0,end:2},replacement:'XX'})
  editor.apply({id:'draft:2',kind:'delete_span',range:{start:3,end:4}})
  const host=new El('div')
  const view=mountSpecEditor(doc,host,{editor,sourceText:'abcd',baseText:'abcd',currentText:'abce',
    currentDigest:'b'.repeat(64)})
  view.action('diff')
  assert.equal(view.error,null)
  assert.equal(host.all().find(n=>'mine' in n.dataset).textContent,'自分の候補: XXc')
  assert.equal(host.all().find(n=>'autoMerge' in n.dataset).dataset.autoMerge,'false')
  assert.equal(editor.draft.operations.length,2)
})

test('inline composition cannot be applied or cancelled before compositionend',()=>{
  const editor=createSpecEditor({draftId:'draft:1',artifactId:'A',baseSnapshotId:'S',baseDigest:'a'.repeat(64)})
  editor.startEdit()
  const host=new El('div')
  const view=mountSpecEditor(doc,host,{editor,sourceText:'a1',elements:[els[0]]})
  view.select('anchor','gutter','c1');view.action('add')
  const field=host.all().find(n=>n.tag==='textarea')
  const apply=()=>host.all().find(n=>n.textContent==='Draft に反映').click()
  field.handlers.compositionstart();field.value='に';field.handlers.input();apply()
  assert.equal(editor.draft.operations.length,0)
  host.all().find(n=>n.textContent==='取消').click()
  assert.equal(view.hasPendingEdit(),true)
  field.value='にほん';field.handlers.compositionend();apply()
  assert.equal(editor.draft.operations[0].replacement,'にほん')
  assert.ok(editor.undo());assert.equal(editor.draft.operations.length,0)
})

test('validation conflict opens three-way view and retains the draft',async()=>{
  const editor=createSpecEditor({draftId:'draft:1',artifactId:'A',baseSnapshotId:'S',baseDigest:'a'.repeat(64)})
  editor.startEdit()
  editor.apply({id:'draft:1',kind:'replace_span',range:{start:0,end:1},replacement:'X'})
  const host=new El('div')
  const view=mountSpecEditor(doc,host,{editor,sourceText:'abc',currentText:'abd',check:async()=>({status:409})})
  await view.action('validate')
  assert.equal(editor.state,'conflict')
  assert.equal(host.all().find(n=>n.dataset.pane==='right').dataset.kind,'merge')
  assert.equal(host.all().find(n=>'mine' in n.dataset).textContent,'自分の候補: Xbc')
  assert.equal(host.all().find(n=>'theirs' in n.dataset).textContent,'現行原本: abd')
  assert.equal(editor.draft.operations.length,1)
})
