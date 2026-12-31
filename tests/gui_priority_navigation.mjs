import test from 'node:test'
import assert from 'node:assert/strict'
import {createReviewNavigation} from '../viewer/components/review-navigation.mjs'
import {informationSection} from '../viewer/components/information-priority.mjs'
import {statusAxisList,statusBadge,requirementStatusAxes} from '../viewer/components/status-badge.mjs'

class Element{
  constructor(tag){this.tag=tag;this.dataset={};this.children=[];this.attrs={}}
  append(...nodes){this.children.push(...nodes)}
  setAttribute(key,value){this.attrs[key]=value}
}
const doc={createElement:tag=>new Element(tag)}

test('execution completion and requests do not imply pass or human approval',()=>{
  for(const [state,label] of [['COMPLETE','処理完了'],['RESULT_STAGED','結果受信済み'],
    ['CANCEL_REQUESTED','取消要求中'],['CANCELLED','取消確定'],['REVIEWED','レビュー記録済み']]){
    const badge=statusBadge(doc,state)
    assert.match(badge.textContent,new RegExp(label))
    assert.doesNotMatch(badge.className,/status-(pass|approved)/)
  }
})

test('critical information remains visible and history is progressive',()=>{
  const content=new Element('p')
  assert.equal(informationSection(doc,{level:'L0',label:'context',content}).tag,'section')
  const warning=informationSection(doc,{level:'L2',critical:true,label:'warning',content})
  assert.equal(warning.tag,'section')
  assert.equal(warning.dataset.critical,'true')
  assert.equal(warning.children[0].textContent,'! warning')
  assert.equal(warning.children[1],content)
  const history=informationSection(doc,{level:'L3',label:'history',content})
  assert.equal(history.tag,'details')
  assert.equal(history.children[0].tag,'summary')
  assert.equal(history.open,false)
  assert.throws(()=>informationSection(doc,{level:'L9'}))
})

test('review history restores location, branches, and bounds memory',()=>{
  const nav=createReviewNavigation(2)
  nav.visit({id:'a',offset:0,queueScroll:5})
  nav.visit({id:'b',offset:50})
  assert.deepEqual(nav.step(-1),{id:'a',offset:0,queueScroll:5})
  nav.visit({id:'c',offset:0})
  assert.equal(nav.canStep(1),false)
  nav.visit({id:'d',offset:0})
  assert.equal(nav.step(-1).id,'c')
  assert.equal(nav.canStep(-1),false)
  nav.reset()
  assert.equal(nav.step(1),null)
})

test('status axes keep approval, result and AI candidate independent',()=>{
  const list=statusAxisList(doc,{result:'PASS',human_approval:'PENDING',semantic_match:'AI_CANDIDATE'})
  assert.equal(list.children.length,18)
  assert.equal(list.children[5].children[0].textContent,'◇ AI候補 (AI_CANDIDATE)')
  assert.equal(list.children[13].children[0].textContent,'✓ 合格 (PASS)')
  assert.equal(list.children[17].children[0].textContent,'○ 未判断 (PENDING)')
  assert.equal(statusBadge(doc,'NOT_APPLICABLE').textContent,'∅ 対象外 (NOT_APPLICABLE)')
})

test('review API states receive the same visual encoding as uppercase states',()=>{
  for(const [state,kind] of [['approved','approved'],['rejected','failed'],['on_hold','warning'],
    ['reproposed','candidate'],['pending','pending']]){
    const badge=statusBadge(doc,state)
    assert.equal(badge.className,'status-badge status-'+kind)
    assert.equal(badge.textContent,statusBadge(doc,state.toUpperCase()).textContent)
  }
  assert.equal(statusBadge(doc,'unrecognized').textContent,'? UNRECOGNIZED')
})

test('automatic verification and unresolved review states retain distinct labels',()=>{
  assert.equal(statusBadge(doc,'auto_verified').textContent,'◇ 自動検査済み (AUTO_VERIFIED)')
  assert.equal(statusBadge(doc,'auto_verified').className,'status-badge status-pending')
  assert.equal(statusBadge(doc,'spec_change_required').className,'status-badge status-warning')
  assert.equal(statusBadge(doc,'conflict').className,'status-badge status-failed')
})

test('requirement trace approval never implies semantic or verification approval',()=>{
  const axes=requirementStatusAxes({statement:'Read is inhibited'},{followAnchor:{id:'A'}})
  assert.equal(axes.spec_definition,'REGISTERED')
  assert.equal(axes.rtl_mapping,'APPROVED')
  for(const key of ['semantic_match','verification_plan','checker','execution','result','evidence_freshness','human_approval'])
    assert.equal(axes[key],'UNKNOWN')
  assert.equal(requirementStatusAxes({}, {previewAnchor:{id:'B'}}).rtl_mapping,'DECISION_PROPOSED')
})
