import test from 'node:test'
import assert from 'node:assert/strict'
import {createDiagramBoundsCache} from '../viewer/rendering/diagram-paint.mjs'
import {evaluateTarget,createRetainedInstances} from '../viewer/rendering/performance-scale.mjs'

test('diagram bounds retain geometry, evict and reset on revision change',()=>{
  const cache=createDiagramBoundsCache(2)
  let reads=0
  const measure=()=>{reads++;return [0,0,10,10]}
  cache.get('a',measure);cache.get('b',measure);cache.get('a',measure)
  cache.get('c',measure);cache.get('b',measure)
  assert.equal(reads,4)
  assert.equal(cache.size,2)
  cache.clear();cache.get('a',measure)
  assert.equal(reads,5)
  assert.equal(cache.get('bad',()=>[NaN,0,0,0]),null)
})

test('mixed and invalid measurements cannot pass a rendering target',()=>{
  const trial={state:'success',correct:true,ms:10,snapshotId:'s1'}
  assert.equal(evaluateTarget('workbench',[trial,{...trial,snapshotId:'s2'}],{required:2}).verdict,'unknown')
  assert.equal(evaluateTarget('workbench',[{...trial,ms:-1}],{required:1}).verdict,'unknown')
})

test('retained scene culls in draw order and uploads contiguous changes only',()=>{
  const item=(entity,x,w=4)=>({entity,x,y:0,w,h:4,symbol:1,style:0})
  const scene=createRetainedInstances([item(1,0),item(2,500),item(3,2)],{tileSize:10})
  assert.deepEqual(scene.visible([0,0,8,8]),[0,2])
  const calls=[],gl={DYNAMIC_DRAW:1,bindBuffer(){},bufferData(_t,b){calls.push(['all',b.length])},
    bufferSubData(_t,offset,b){calls.push(['part',offset,b.length])}}
  const gpu={}
  scene.upload(gl,0,gpu)
  scene.update(2,item(2,1));scene.update(3,item(3,3))
  assert.deepEqual(scene.visible([0,0,8,8]),[0,1,2])
  scene.upload(gl,0,gpu)
  assert.deepEqual(calls,[['all',72],['part',24,48]])
  assert.deepEqual(scene.dirtyRanges(),[])
})
