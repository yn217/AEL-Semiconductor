import assert from 'node:assert/strict'
import {test} from 'node:test'
import {setupTraceDock,traceRoleLabel} from '../viewer/features/trace-graph/trace-dock.mjs'

globalThis.window={addEventListener(){},removeEventListener(){}}

test('trace roles retain their stored identity and distinguish inhibition',()=>{
  assert.equal(traceRoleLabel('acceptance'),'受付 (acceptance)')
  assert.equal(traceRoleLabel('state_update'),'状態更新 (state_update)')
  assert.equal(traceRoleLabel('output'),'出力 (output)')
  assert.equal(traceRoleLabel('inhibition'),'禁止条件 (inhibition)')
  assert.equal(traceRoleLabel('custom'),'custom')
  assert.equal(traceRoleLabel(null),'未登録')
})

class Element {
  constructor(){this.children=[];this.attributes={};this.hidden=false;this.value='all';this.elements={}}
  append(...nodes){this.children.push(...nodes)}
  after(...nodes){}
  before(...nodes){}
  replaceChildren(...nodes){this.children=nodes}
  setAttribute(key,value){this.attributes[key]=value}
  closest(key){return this.querySelector(key)}
  querySelector(key){return this.elements[key]??=(new Element())}
  querySelectorAll(){return []}
}

test('child requirement links are labeled and navigate to their owner',async()=>{
  const dock=new Element()
  globalThis.document={addEventListener(){},removeEventListener(){},getElementById:()=>dock,createElement:()=>new Element()}
  const get=key=>dock.querySelector(key)
  get('[data-trace-body]').hidden=true
  let opened
  const item={owner:'REQ-CHILD',ref:{role:'guard'},trace:{id:'TR-CHILD',reviewState:'approved'}}
  const render=setupTraceDock({loadPage:async()=>({items:[item],total:1}),
    loadSources:async()=>({items:[],total:0}),openOwner:id=>{opened=id}})
  render({id:'REQ-PARENT'});get('[data-trace-toggle]').onclick()
  await Promise.resolve()
  const name=get('tbody').children[0].children[0]
  assert.equal(name.children[2].textContent,'下位要求 · REQ-CHILD')
  name.children[1].onclick()
  const ownerButton=get('[data-trace-detail]').children.find(n=>n.textContent==='元の要求を開く · REQ-CHILD')
  assert.ok(ownerButton);ownerButton.onclick()
  assert.equal(opened,'REQ-CHILD')
})

test('dock requests global state pages and discards obsolete responses',async()=>{
  const dock=new Element()
  globalThis.document={addEventListener(){},removeEventListener(){},getElementById:()=>dock,createElement:()=>new Element()}
  const get=key=>dock.querySelector(key), pending=[]
  get('[data-trace-body]').hidden=true
  let jumped,reviewed
  const item={anchor:{valid:true,snapshot:{span:{startLine:4}}},owner:'REQ-1',
    ref:{role:'guard'},trace:{id:'TR-1',reviewState:'stale',rationale:'changed'}}
  const render=setupTraceDock({loadPage:(...args)=>new Promise(resolve=>pending.push({args,resolve})),
    loadSources:async()=>({items:[],total:0}),
    jump:(a,r)=>{jumped=[a,r]},review:id=>{reviewed=id}})
  render({id:'REQ-1'})
  assert.equal(pending.length,0)
  get('[data-trace-toggle]').onclick()
  get('[data-trace-filter]').value='stale'
  const filtered=get('[data-trace-filter]').onchange()
  assert.equal(pending[0].args[3].aborted,true)
  assert.equal(pending[1].args[2],'stale')
  pending[1].resolve({items:[item],total:101,counts:{approved:1,proposed:2,stale:101,rejected:0}});await filtered
  assert.match(get('[data-trace-count]').textContent,/失効 101/)
  pending[0].resolve({items:[],total:0});await Promise.resolve()
  const row=get('tbody').children[0]
  assert.equal(row.children[3].textContent,'changed')
  assert.equal(row.children[4].textContent,'失効')
  row.children[1].children[0].onclick()
  assert.equal(jumped[1].id,'REQ-1')
  const selected=row.children[0].children[1]
  selected.onclick()
  assert.equal(get('tbody').children[0],row)
  assert.equal(selected.attributes['aria-pressed'],'true')
  get('[data-trace-detail]').children.find(child=>child.textContent==='関連付けをレビュー').onclick()
  assert.equal(reviewed,'TR-1')
  const next=get('[data-trace-next]').onclick()
  assert.equal(pending[2].args[1],100)
  pending[2].resolve({items:[],total:101});await next
})

test('failed relationship page can be retried without changing selection',async()=>{
  const dock=new Element()
  globalThis.document={addEventListener(){},removeEventListener(){},getElementById:()=>dock,createElement:()=>new Element()}
  const get=key=>dock.querySelector(key)
  get('[data-trace-body]').hidden=true
  const calls=[]
  const render=setupTraceDock({loadPage:async(id,start)=>{
    calls.push([id,start])
    if(calls.length===1)throw Error('offline')
    return {items:[],total:0}
  }})
  render({id:'REQ-2'});get('[data-trace-toggle]').onclick()
  await Promise.resolve()
  const retry=get('[data-trace-detail]').children.find(child=>child.textContent==='関連付けを再取得')
  assert.ok(retry);await retry.onclick()
  assert.deepEqual(calls,[['REQ-2',0],['REQ-2',0]])
})

test('invalid links have a separate status filter',async()=>{
  const dock=new Element()
  globalThis.document={addEventListener(){},removeEventListener(){},getElementById:()=>dock,createElement:()=>new Element()}
  const get=key=>dock.querySelector(key), calls=[]
  get('[data-trace-body]').hidden=true
  const render=setupTraceDock({loadPage:async(id,start,state)=>{
    calls.push(state)
    return {items:[],total:0,counts:{invalid:2}}
  }})
  render({id:'REQ'});get('[data-trace-toggle]').onclick()
  await Promise.resolve()
  const toolbar=get('[data-trace-count]').closest('.trace-toolbar')
  const invalid=toolbar.children[0].children.find(button=>button.textContent==='無効 2')
  assert.ok(invalid)
  invalid.onclick();await Promise.resolve()
  assert.deepEqual(calls,['all','invalid'])
})
