import assert from 'node:assert/strict'
import {createRelatedStepQueue} from '../viewer/related-step-queue.mjs'

const flush=()=>new Promise(resolve=>setImmediate(resolve))
{
  let release
  const seen=[]
  const queue=createRelatedStepQueue({
    context:()=> 'REQ',
    move:async step=>{
      seen.push(step)
      if(seen.length===1)await new Promise(resolve=>{release=resolve})
      return true
    }
  })
  queue.enqueue(1);queue.enqueue(1);queue.enqueue(-1);queue.enqueue(1)
  assert.deepEqual(seen,[1])
  release();await flush()
  assert.deepEqual(seen,[1,1,-1,1])
}
{
  let key='A',release,canceled=0
  const seen=[],boundaries=[]
  const queue=createRelatedStepQueue({
    context:()=>key,
    cancel:()=>{canceled++;release(false)},
    move:async step=>{
      seen.push([key,step])
      if(seen.length===1)return await new Promise(resolve=>{release=resolve})
      return false
    },
    boundary:step=>boundaries.push(step)
  })
  queue.enqueue(1);queue.enqueue(1)
  key='B';queue.enqueue(-1);await flush()
  assert.equal(canceled,1)
  assert.deepEqual(seen,[['A',1],['B',-1]])
  assert.deepEqual(boundaries,[-1])
}
console.log('Related step queue: PASS')
