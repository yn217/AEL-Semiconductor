import assert from 'node:assert/strict'
import {draftRecovery,previousDrafts} from '../viewer/features/gap-review/session-draft.mjs'

const data=new Map(), storage={get length(){return data.size},key:i=>[...data.keys()][i]??null,
  getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)}
const base={projectId:'P',snapshotId:'old',profileId:'F',artifactId:'A',contentHash:'hash',range:'1:1-1:2'}
const draft={fields:{id:'REQ-A',title:'t',statement:'s',scope:'leaf',parent:'',condition:'c',reason:'r'},rows:[]}
assert.equal(draftRecovery(storage,base).write(draft),true)
assert.equal(draftRecovery(storage,{...base,snapshotId:'new'}).read(),null)
assert.deepEqual(previousDrafts(storage,{...base,snapshotId:'new'})[0].value,draft)
for(const change of [{projectId:'Q'},{profileId:'G'},{contentHash:'other'},{range:'2:1-2:2'},{artifactId:'B'}])
  assert.deepEqual(previousDrafts(storage,{...base,snapshotId:'new',...change}),[])
assert.equal(previousDrafts(storage,base).length,0)
console.log('Draft revision recovery isolation OK')
