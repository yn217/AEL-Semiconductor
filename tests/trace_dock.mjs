import assert from 'node:assert/strict'
import {test} from 'node:test'
import {setupTraceDock} from '../viewer/trace-dock.mjs'

class Element {
  constructor(tag='div'){this.tag=tag;this.children=[];this.attributes={};this.hidden=false;this.value='all'}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(...nodes){this.children=nodes}
  setAttribute(key,value){this.attributes[key]=value}
  querySelector(key){return this.elements[key]??=(new Element(key))}
}

test('trace dock pages, filters, inspects and navigates',async()=>{
  const dock=new Element();dock.elements={}
  globalThis.document={getElementById:()=>dock,createElement:tag=>new Element(tag)}
  const get=key=>dock.querySelector(key)
  get('[data-trace-body]').hidden=true
  const anchor={id:'ANC-1',valid:true,artifact:'RTL',snapshot:{span:{startLine:4}}}
  const ref={role:'guard'}, t={id:'TR-1',reviewState:'approved',rationale:'reviewed'}
  const target={anchor,refs:[{ref,t,node:{id:'REQ-1'}}],count:1,allApproved:true,anyApproved:true}
  let jumped=null, reviewed=null, requested=null
  const render=setupTraceDock({loadPage:async()=>({targets:[target]}),
    loadReasons:async(id,a,start)=>{requested=[id,a,start];return {items:target.refs,total:1}},
    jump:(a,r)=>{jumped=[a.id,r.id]},review:id=>{reviewed=id}})
  render({id:'REQ-1'},{targets:[target],targetCount:1})
  const row=get('tbody').children[0]
  row.children[1].children[0].onclick()
  assert.deepEqual(jumped,['ANC-1','REQ-1'])
  await row.children[0].children[0].onclick()
  assert.deepEqual(requested,['REQ-1','ANC-1',0])
  get('[data-trace-detail]').children[1].children[3].onclick()
  assert.equal(reviewed,'TR-1')
  get('[data-trace-filter]').value='stale';get('[data-trace-filter]').onchange()
  assert.equal(get('tbody').children[0].children[0].colSpan,4)
  get('[data-trace-toggle]').onclick()
  assert.equal(get('[data-trace-body]').hidden,false)
})
