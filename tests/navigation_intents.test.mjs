import test from 'node:test'
import assert from 'node:assert/strict'
import {createNavigationIntents,workspaceHistoryDirection} from '../viewer/state/navigation-intents.mjs'
import {createSelectionContext} from '../viewer/state/selection-context.mjs'
import {createCoordinator,createUserEventGuard} from '../viewer/components/selection-event.mjs'

test('workspace history shortcuts respect editing, modifiers and available visits',()=>{
  const key={altKey:true,key:'ArrowLeft'}
  assert.equal(workspaceHistoryDirection(key,{canBack:true}),-1)
  assert.equal(workspaceHistoryDirection({...key,key:'ArrowRight'},{canForward:true}),1)
  assert.equal(workspaceHistoryDirection(key,{}),0)
  for(const extra of [{isComposing:true},{keyCode:229},{ctrlKey:true},{shiftKey:true},
    {defaultPrevented:true},{target:{isContentEditable:true}},{target:{closest:()=>({})}}])
    assert.equal(workspaceHistoryDirection({...key,...extra},{canBack:true}),0)
})

test('direct selection cancels a catalog open, including a late response', async ()=>{
  const intents=createNavigationIntents()
  const pending=intents.begin()
  let release, selected='REQ-A'
  const response=new Promise(resolve=>{release=resolve})
  const open=response.then(id=>{if(!pending.signal.aborted)selected=id})
  intents.cancel()
  selected='REQ-B'
  release('REQ-C')
  await open
  assert.equal(selected,'REQ-B')
})

test('a catalog open keeps its own intent while superseding older opens', ()=>{
  const intents=createNavigationIntents()
  const first=intents.begin(), second=intents.begin()
  assert.equal(first.signal.aborted,true)
  intents.cancel(second)
  assert.equal(second.signal.aborted,false)
  intents.cancel()
  assert.equal(second.signal.aborted,true)
})

test('a late failure cannot replace feedback for the current navigation', ()=>{
  const intents=createNavigationIntents(), first=intents.begin(), second=intents.begin(), messages=[]
  assert.equal(intents.reportError(first,Error('old'),e=>messages.push(e.message)),false)
  assert.equal(intents.reportError(second,Error('current'),e=>messages.push(e.message)),true)
  intents.cancel()
  assert.equal(intents.reportError(second,Error('late'),e=>messages.push(e.message)),false)
  assert.deepEqual(messages,['current'])
})

test('100 selections reject old responses across source and verification lanes', ()=>{
  const context=createSelectionContext({project:'P',profile:'F',revisionId:'R'})
  const responses=[]
  for(let i=0;i<100;i++){
    context.select('Requirement',i%2?'REQ-B':'REQ-A')
    for(const lane of ['source','verification'])
      responses.push({ticket:context.begin(lane,{scope:'read'}),lane,value:i})
  }
  let accepted=0
  for(const {ticket,lane,value} of responses.reverse()){
    if(context.finish(ticket,'ok',value))accepted++
  }
  assert.equal(accepted,2)
  for(const lane of ['source','verification'])assert.equal(context.view(lane).data,99)
  assert.equal(context.value().primary.id,'REQ-B')
})

test('repeated related searches for one selection discard late results and reveals', async ()=>{
  const coordinator=createCoordinator('S','P'), guard=createUserEventGuard()
  const ticket=coordinator.userSelect('REQ-A','L'), tabKey=['rtl','source','S','P']
  const panes={R:{tabKey,follow:true}}, link=target=>[{paneId:'R',tabKey,kind:'direct',target}]
  let completeOld,completeNew
  const old=coordinator.search(ticket,()=>new Promise(resolve=>{completeOld=resolve}),panes)
  const latest=coordinator.search(ticket,()=>new Promise(resolve=>{completeNew=resolve}),panes)
  completeNew(link('new'))
  const result=await latest
  completeOld(link('old'))
  assert.equal((await old).status,'discarded')
  assert.equal(coordinator.related[0].target,'new')
  const next=coordinator.search(ticket,async()=>link('newer'),panes)
  assert.equal(coordinator.deliver(result.reveals[0],panes,guard,()=>assert.fail('stale reveal')),false)
  const newer=await next
  assert.equal(coordinator.deliver(newer.reveals[0],panes,guard,()=>{}),true)
})
