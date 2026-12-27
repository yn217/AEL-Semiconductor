import assert from 'node:assert/strict'
import {createRelatedStepQueue} from '../viewer/state/related-step-queue.mjs'

const flush=()=>new Promise(resolve=>setImmediate(resolve))
{
  let revision=1,release,canceled=0
  const seen=[]
  const queue=createRelatedStepQueue({
    context:()=>['A',revision].join('|'),
    cancel:()=>{canceled++;release(false)},
    move:async step=>{
      seen.push(step)
      if(seen.length===1)return new Promise(resolve=>{release=resolve})
      return true
    }
  })
  queue.enqueue(1);queue.enqueue(1)
  // The selection changed A → B → A while the first request was pending.
  revision=3
  queue.enqueue(-1)
  await flush()
  assert.equal(canceled,1)
  assert.deepEqual(seen,[1,-1])
}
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
{
  let key='A',reject
  const errors=[],boundaries=[],seen=[]
  const queue=createRelatedStepQueue({
    context:()=>key,
    cancel:()=>reject(Object.assign(Error('cancelled'),{name:'AbortError'})),
    move:async step=>{
      seen.push([key,step])
      if(key==='A')return new Promise((_,fail)=>{reject=fail})
      return true
    },
    error:error=>errors.push(error),boundary:step=>boundaries.push(step)
  })
  queue.enqueue(1);queue.enqueue(1)
  key='B';queue.enqueue(-1);await flush()
  assert.deepEqual(seen,[['A',1],['B',-1]])
  assert.deepEqual(errors,[]);assert.deepEqual(boundaries,[])
}
{
  const errors=[],boundaries=[]
  const queue=createRelatedStepQueue({context:()=> 'REQ',move:async()=>{throw Error('network')},
    error:error=>errors.push(error.message),boundary:step=>boundaries.push(step)})
  queue.enqueue(1);await flush()
  assert.deepEqual(errors,['network']);assert.deepEqual(boundaries,[])
}
{
  let key='A',reject
  const errors=[]
  const queue=createRelatedStepQueue({
    context:()=>key,
    move:async()=>new Promise((_,fail)=>{reject=fail}),
    error:error=>errors.push(error.message)
  })
  queue.enqueue(1)
  key='B';reject(Error('network'));await flush()
  assert.deepEqual(errors,[])
}
console.log('Related step queue: PASS')
