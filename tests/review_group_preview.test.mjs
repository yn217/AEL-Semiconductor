import test from 'node:test'
import assert from 'node:assert/strict'
import {matchesGroupPreview,confirmedGroupIds} from '../viewer/features/gap-review/group-preview.mjs'

const request={expectedSnapshotId:'S1',profileId:'P',reviews:[
  {targetId:'A',targetDigest:'da',reason:' checked '},
  {targetId:'B',targetDigest:'db',reason:'reviewed'}]}
const response=()=>({snapshotId:'S1',profileId:'P',data:{
  snapshotId:'S1',profileId:'P',previewDigest:'token',
  targets:[{id:'A',digest:'da',reason:'checked'},{id:'B',digest:'db',reason:'reviewed'}]}})

test('group preview requires the exact ordered target, digest, reason and version',()=>{
  assert.equal(matchesGroupPreview(request,response()),true)
  for(const change of [
    r=>r.snapshotId='S2',
    r=>r.data.profileId='other',
    r=>r.data.targets.reverse(),
    r=>r.data.targets.pop(),
    r=>r.data.targets[1].id='A',
    r=>r.data.targets[0].digest='changed',
    r=>r.data.targets[0].reason='different',
    r=>r.data.previewDigest=''
  ]){
    const r=response();change(r)
    assert.equal(matchesGroupPreview(request,r),false)
  }
})

test('every previewed target requires its own confirmation',()=>{
  const targets=[{id:'B'},{id:'A'}],confirmed=new Set(['A'])
  assert.equal(confirmedGroupIds(targets,confirmed),null)
  confirmed.add('B')
  assert.deepEqual(confirmedGroupIds(targets,confirmed),['B','A'])
  confirmed.add('C')
  assert.equal(confirmedGroupIds(targets,confirmed),null)
  assert.equal(confirmedGroupIds([{id:'A'},{id:'A'}],new Set(['A'])),null)
})
