import test from 'node:test'
import assert from 'node:assert/strict'
import {createSpecEditor,mountSpecEditor} from '../viewer/features/spec-rtl/spec-editor.mjs'
import {patternFieldTargets} from '../viewer/features/verification-plan/pattern-editor.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attrs={};this.events={};this.style={};this.textContent=''}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(...nodes){this.children=nodes}
  setAttribute(k,v){this.attrs[k]=v}
  addEventListener(k,v){this.events[k]=v}
  fire(k){this.events[k]?.({preventDefault(){}})}
  all(){return this.children.flatMap(n=>[n,...n.all()])}
}
const doc={createElement:tag=>new Element(tag)}

test('prose anchor opens a UTF-8 source draft and renders its actual diff',()=>{
  const editor=createSpecEditor({draftId:'draft:1',artifactId:'SPEC',baseSnapshotId:'S',baseDigest:'b'.repeat(64)})
  editor.startEdit()
  const host=new Element('div')
  mountSpecEditor(doc,host,{editor,sourceText:'日本語',elements:[{id:'A',kind:'text',text:'日本語',
    sourceMap:{resolved:true,byteSpan:{start:0,end:9},anchorRef:'A',digest:'a'.repeat(64)}}]})
  const find=predicate=>host.all().find(predicate)
  find(n=>n.dataset.elementId==='A').fire('click')
  find(n=>n.dataset.action==='add').fire('click')
  const field=find(n=>n.tag==='textarea')
  assert.equal(field.value,'日本語')
  field.value='変更';field.fire('input')
  find(n=>n.textContent==='Draft に反映').fire('click')
  assert.equal(editor.draft.operations[0].replacement,'変更')
  assert.equal(editor.draft.operations[0].targetAnchorRef,'A')
  assert.equal(find(n=>'candidate' in n.dataset).textContent,'候補: 変更')
  find(n=>n.dataset.action==='add').fire('click')
  const amended=find(n=>n.tag==='textarea')
  assert.equal(amended.value,'変更')
  amended.value='再変更';amended.fire('input')
  find(n=>n.textContent==='Draft に反映').fire('click')
  assert.equal(editor.draft.operations[0].replacement,'再変更')
  editor.undo();assert.equal(editor.draft.operations[0].replacement,'変更')
  editor.redo();assert.equal(editor.draft.operations[0].replacement,'再変更')
})

test('SVA navigation requires an explicit trace and a valid registered anchor',()=>{
  const records=[
    {kind:'Artifact',id:'SVA',artifactKind:'sva',path:'check.sv'},
    {kind:'Anchor',id:'A',artifact:'SVA',valid:true,snapshot:{span:{startLine:4}}},
    {kind:'Anchor',id:'OLD',artifact:'SVA',valid:false},
    {kind:'Trace',id:'T',from:{id:'P',fieldId:'CP'},to:{id:'SVA'},reviewState:'proposed'}
  ]
  assert.deepEqual(patternFieldTargets(records,'P','CP','sva').map(x=>[x.id,x.scope,x.reviewState]),
    [['A','artifact','proposed']])
  assert.deepEqual(patternFieldTargets(records,'P','OTHER','sva'),[])
  assert.deepEqual(patternFieldTargets(records,'P','CP','source'),[])
})
