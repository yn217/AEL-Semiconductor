import test from 'node:test'
import assert from 'node:assert/strict'
import {structuredPreview} from '../viewer/features/spec-rtl/structured-edit-preview.mjs'
import {mountComparisonLayout,workflowStep,resizeAdjacent} from '../viewer/features/workflow/comparison-layout.mjs'

test('resizing preserves adjacent total and minimum without moving other panes',()=>{
  assert.deepEqual(resizeAdjacent([400,400,400],0,500,280),[520,280,400])
  assert.deepEqual(resizeAdjacent([400,400,400],1,-500,280),[400,280,520])
  assert.deepEqual(resizeAdjacent([100,100],0,20,280),[100,100])
})

test('structured preview preserves missing, undefined, zero and distinct requirement kinds',()=>{
  const text=structuredPreview('ACCEPT',{
    condition:{kind:'dont_care'},expected:{kind:'value',value:'0'},timing:{kind:'undefined'}
  })
  assert.match(text,/条件 · don't care/)
  assert.match(text,/期待値 · 値 · 0/)
  assert.match(text,/時間・観測相 · 未定義/)
  assert.match(text,/受入 ID · 空欄/)
  assert.doesNotMatch(text,/効果/)
  assert.throws(()=>structuredPreview('REQ',{condition:{kind:'invalid'}}))
})

test('layout switching keeps the same panes and reports the selected arrangement',()=>{
  const doc={createElement:()=>({dataset:{},style:{},children:[],setAttribute(k,v){this[k]=v},
    append(child){this.children.push(child)}})}
  const host=doc.createElement(), panes=[doc.createElement(),doc.createElement()]
  let controls,changed
  host.before=el=>{controls=el}
  const layout=mountComparisonLayout(doc,host,panes,{onChange:value=>{changed=value}})
  assert.equal(layout.split,'horizontal')
  controls.children[1].onclick()
  assert.equal(host.dataset.split,'vertical')
  assert.equal(changed,'vertical')
  assert.equal(controls.children[1]['aria-pressed'],'true')
  assert.equal(panes[0].style.overflow,'auto')
})

test('navigation respects composition and keyboard modifiers',()=>{
  assert.equal(workflowStep({key:'ArrowDown'},1,3),2)
  assert.equal(workflowStep({key:'ArrowDown',isComposing:true},1,3),null)
  assert.equal(workflowStep({key:'ArrowDown',keyCode:229},1,3),null)
  assert.equal(workflowStep({key:'ArrowDown',ctrlKey:true},1,3),null)
})
