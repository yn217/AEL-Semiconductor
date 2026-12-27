import test from 'node:test'
import assert from 'node:assert/strict'
import {ledgerGroups,ledgerPage,ledgerDetail} from '../viewer/services/run-ledger-view.mjs'

test('attempts, staged output and committed results stay separate',()=>{
  const groups=ledgerGroups({attempts:[{state:'DONE'}],staged:[{key:'A'}],committed:[],remaining:['A']})
  assert.equal(groups.find(g=>g.key==='committed').items.length,0)
  assert.equal(groups.find(g=>g.key==='remaining').items[0],'A')
  assert.equal(groups.find(g=>g.key==='attempts').items.length,1)
})
test('pages are bounded and detail excludes raw payload',()=>{
  const page=ledgerPage(Array.from({length:28},(_,i)=>i),25)
  assert.deepEqual(page.items,[25,26,27])
  assert.equal(page.next,null)
  assert.equal(page.previous,0)
  assert.deepEqual(ledgerDetail({attempt_id:'A',state:'RUNNING',payload:'private'}),{attempt_id:'A',state:'RUNNING'})
})
