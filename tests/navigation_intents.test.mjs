import test from 'node:test'
import assert from 'node:assert/strict'
import {createNavigationIntents} from '../viewer/state/navigation-intents.mjs'
import {createSelectionContext} from '../viewer/state/selection-context.mjs'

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
