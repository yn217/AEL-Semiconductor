import test from 'node:test'
import assert from 'node:assert/strict'
import {draftRecovery,clearManualSessionDrafts} from '../viewer/features/gap-review/session-draft.mjs'

test('recovery is isolated by source version and rejects malformed drafts',()=>{
  const data=new Map()
  const storage={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)}
  const id={snapshotId:'s',profileId:'p',artifactId:'a',contentHash:'h',range:'1:1-1:4'}
  const draft={fields:{id:'REQ-A',title:'t',statement:'s',scope:'leaf',parent:'',condition:'c',reason:'r'},rows:[]}
  const store=draftRecovery(storage,id)
  assert.equal(store.write(draft),true)
  assert.deepEqual(store.read(),draft)
  assert.equal(draftRecovery(storage,{...id,contentHash:'other'}).read(),null)
  store.write({fields:{},rows:[]})
  assert.equal(store.read(),null)
  store.clear()
  assert.equal(data.size,0)
})

test('unavailable browser storage does not prevent editing',()=>{
  const unavailable={getItem(){throw Error()},setItem(){throw Error()},removeItem(){throw Error()}}
  const store=draftRecovery(unavailable,{})
  assert.equal(store.read(),null)
  assert.equal(store.write({}),false)
  store.clear()
})

test('revocation clears all manual recovery data without removing unrelated settings',()=>{
  const data=new Map([
    ['sael:manual-requirement:v1:a','private'],['sael:manual-requirement:v2:b','private'],
    ['sael:manual-requirement-submission:v2:c','receipt'],
    ['sael:manual-requirement-continuation:v1','private'],['theme','dark']
  ])
  const storage={get length(){return data.size},key:i=>[...data.keys()][i],removeItem:k=>data.delete(k)}
  clearManualSessionDrafts(storage)
  assert.deepEqual([...data],[['theme','dark']])
})
