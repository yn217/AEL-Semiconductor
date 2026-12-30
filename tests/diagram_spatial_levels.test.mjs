import test from 'node:test'
import assert from 'node:assert/strict'
import {createDiagramSpatialIndex,transformedDiagramBounds} from '../viewer/rendering/diagram-paint.mjs'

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

test('affine diagram bounds include rotated and reflected corners',()=>{
  assert.deepEqual(transformedDiagramBounds({x:1,y:2,width:3,height:4},
    {a:0,b:1,c:-1,d:0,e:10,f:20}),[4,21,8,24])
  assert.deepEqual(transformedDiagramBounds({x:1,y:2,width:3,height:4},
    {a:-2,b:0,c:0,d:1,e:0,f:0}),[-8,2,-2,6])
})

test('overflow geometry remains searchable after the first query',()=>{
  const index=createDiagramSpatialIndex([0,0,100,100])
  for(let i=0;i<1000;i++)index.add(i,[200+i*10,0,205+i*10,5])
  assert.deepEqual(index.query([220,0,1,1]).items.map(e=>e.id),[2])
  index.add('new',[220,0,221,1])
  assert.deepEqual(index.query([220,0,1,1]).items.map(e=>e.id).sort(),[2,'new'].sort())
  assert.equal(index.query([200,0,10000,5],2).more,true)
})
