import test from 'node:test'
import assert from 'node:assert/strict'
import {createDiagramSpatialIndex} from '../viewer/rendering/diagram-paint.mjs'

test('coarse and fine diagram grids match viewport intersections',()=>{
  const index=createDiagramSpatialIndex([0,0,1000,1000])
  const items=Array.from({length:400},(_,i)=>{
    const x=(i*37)%900,y=(i*73)%900
    return {id:i,bounds:[x,y,Math.min(1000,x+(i%3?20:400)),Math.min(1000,y+90)]}
  })
  items.push({id:400,bounds:[990,990,1000,1000]},{id:401,bounds:[-20,0,10,10]})
  for(const {id,bounds} of items)index.add(id,bounds)
  for(const [x,y,w,h] of [[0,0,10,10],[400,300,40,60],[1000,1000,0,0],[-20,0,5,5]]){
    const expected=items.filter(({bounds:[l,t,r,b]})=>r>=x&&b>=y&&l<=x+w&&t<=y+h).map(a=>a.id)
    const result=index.query([x,y,w,h],1000)
    assert.equal(result.more,false)
    assert.deepEqual(result.items.map(a=>a.id).sort((a,b)=>a-b),expected.sort((a,b)=>a-b))
  }
})
