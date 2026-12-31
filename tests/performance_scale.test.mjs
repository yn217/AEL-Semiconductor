import test from 'node:test'
import assert from 'node:assert/strict'
import {INSTANCE_BYTES,packInstances,unpackInstance,encodeScene,decodeScene,buildPyramid,summarizeBucket,
  evaluateTarget,createPrefetchQueue} from '../viewer/rendering/performance-scale.mjs'

const item=i=>({x:i,y:i*2,w:4,h:8,symbol:i%7,style:3,entity:4_000_000_000+i})
test('instance is 24 bytes and round-trips',()=>{
  assert.equal(INSTANCE_BYTES,24)
  const b=packInstances([item(1),item(2)])
  assert.equal(b.byteLength,48)
  assert.deepEqual(unpackInstance(b,1),item(2))
})
test('out-of-range fields rejected',()=>{
  assert.throws(()=>packInstances([{...item(0),symbol:65536}]),RangeError)
  assert.throws(()=>packInstances([{...item(0),entity:-1}]),RangeError)
  assert.throws(()=>packInstances([{...item(0),x:NaN}]),RangeError)
})
test('scene decode accepts valid and rejects each corruption',()=>{
  const key={snapshot:'s1',profile:'p1'}, buf=encodeScene({...key,items:[item(1),item(2),item(3)]})
  const ok=decodeScene(buf,key);assert.ok(ok.ok);assert.equal(ok.count,3)
  assert.deepEqual(unpackInstance(buf,2,ok.offset),item(3))
  const mut=f=>{const c=buf.slice(0);f(new DataView(c));return decodeScene(c,key).reason}
  assert.equal(mut(d=>d.setUint32(0,0,true)),'bad-magic')
  assert.equal(mut(d=>d.setUint16(4,99,true)),'unknown-version')
  assert.equal(mut(d=>d.setUint16(6,0x0201,true)),'endian-mismatch')
  assert.equal(mut(d=>d.setUint32(8,1,true)),'length-mismatch')
  assert.equal(mut(d=>d.setUint32(16,16,true)),'bad-stride-or-count')
  assert.equal(mut(d=>d.setUint32(12,0xffffffff,true)),'bad-stride-or-count')
  assert.equal(mut(d=>d.setUint8(buf.byteLength-1,d.getUint8(buf.byteLength-1)^1)),'digest-mismatch')
  assert.equal(decodeScene(buf.slice(0,10),key).reason,'truncated')
  assert.equal(decodeScene(buf,{snapshot:'s2',profile:'p1'}).reason,'snapshot-or-profile-mismatch')
  assert.equal(decodeScene(buf,{snapshot:'s1',profile:'p2'}).reason,'snapshot-or-profile-mismatch')
})
test('pyramid upper levels equal direct summary without double counting',()=>{
  const v=[{v:0},{v:0},{v:1},{u:true},{v:1},null,{v:5},{v:5},{v:0},{v:2},{v:2}]
  const levels=buildPyramid(v,3), top=levels.at(-1)[0]
  assert.deepEqual(top,summarizeBucket(v))
  assert.equal(top.transitions,5);assert.ok(top.hasUnknown)
  assert.equal(top.min,0);assert.equal(top.max,5)
  assert.equal(levels[0][5].n,0)
  assert.equal(summarizeBucket([null]).min,null)
  assert.notDeepEqual(summarizeBucket([null]),summarizeBucket([{u:true}]))
  assert.throws(()=>buildPyramid(v,1),RangeError)
})
test('dump gaps do not create transitions across missing samples',()=>{
  const samples=[{v:0},null,null,{v:1}]
  assert.equal(summarizeBucket(samples).transitions,0)
  assert.equal(buildPyramid(samples,2).at(-1)[0].transitions,0)
})
test('short pulse survives aggregation',()=>{
  const v=Array(100).fill({v:0});v[50]={v:1}
  assert.equal(buildPyramid(v,10).at(-1)[0].transitions,2)
})
test('targets stay unknown unless 30 verified successes',()=>{
  const t=(ms,o={})=>({state:'success',correct:true,ms,snapshotId:'s',profileId:'p',
    fixtureDigest:'fixture',buildDigest:'build',cacheMode:'warm',...o})
  const thirty=ms=>Array.from({length:30},()=>t(ms))
  assert.equal(evaluateTarget('hierarchy',[]).verdict,'unknown')
  assert.equal(evaluateTarget('hierarchy',thirty(10).slice(0,29)).verdict,'unknown')
  assert.equal(evaluateTarget('hierarchy',[...thirty(10).slice(1),t(1,{correct:false})]).verdict,'unknown')
  assert.equal(evaluateTarget('hierarchy',[...thirty(10).slice(1),{state:'timeout'}]).verdict,'unknown')
  assert.equal(evaluateTarget('hierarchy',thirty(10)).verdict,'pass')
  assert.equal(evaluateTarget('hierarchy',thirty(10).map(t=>({...t,fixtureDigest:null}))).verdict,'unknown')
  assert.equal(evaluateTarget('hierarchy',thirty(51)).verdict,'fail')
  assert.equal(evaluateTarget('nope',thirty(1)).verdict,'unknown')
})
test('prefetch honors budget, generation and foreground',()=>{
  const q=createPrefetchQueue({byteBudget:100})
  assert.ok(q.enqueue({generation:0,bytes:60}))
  assert.ok(!q.enqueue({generation:0,bytes:60}))
  assert.equal(q.next({foregroundBusy:true}),null)
  q.bumpGeneration();assert.equal(q.queued,0)
  assert.ok(!q.enqueue({generation:0,bytes:1}))
  assert.ok(q.enqueue({generation:1,bytes:100}))
})
