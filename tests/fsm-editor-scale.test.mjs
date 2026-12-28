import test from 'node:test'
import assert from 'node:assert/strict'
import {graphPositions,graphEdges,graphViewportIndex,fitGraphViewport,edgeViews,semanticDigest} from '../viewer/features/operation-combination/fsm-editor.mjs'
import {transitionMatrix,validStoredLayout} from '../viewer/features/contracts/fsm-contract.mjs'

const fsm={id:'F',states:Array.from({length:1500},(_,i)=>({id:'S'+i})),
  transitions:Array.from({length:3000},(_,i)=>({id:'T'+i,from:'S'+(i%1500),to:'S'+((i+1)%1500),event:'E'+(i%200)}))}

test('spatial query bounds large graphs and includes crossing edges',()=>{
  const positions=graphPositions(fsm),edges=graphEdges(fsm,positions),index=graphViewportIndex(positions,edges)
  const small=index.query({left:0,right:900,top:0,bottom:420},{states:250,edges:400})
  assert.ok(small.states.length>0&&small.states.length<250)
  const all=index.query({left:-100,right:20000,top:-100,bottom:20000},{states:20,edges:30})
  assert.equal(all.states.length,20);assert.equal(all.edges.length,30);assert.equal(all.overflow,true)
  assert.equal(edgeViews(fsm)[1500].ordinal,2)
  assert.ok(fitGraphViewport(positions).zoom>0)
})

test('matrix pages bound the Cartesian product and retain parallel transitions',()=>{
  const page=transitionMatrix(fsm,{rowStart:30,rowSize:30,eventStart:12,eventSize:12})
  assert.equal(page.rows.length,30);assert.equal(page.events.length,12)
  assert.equal(page.totalRows,1500);assert.equal(page.totalEvents,200)
  assert.deepEqual(page.rows[0].cells[0].transitions,[])
})

test('stored layout validation rejects invalid coordinates and revisions',()=>{
  const layout={fsmRef:'F',layoutRevision:2,nodePositions:{S0:{x:1,y:2}},edgeRoutes:{},viewport:{x:0,y:0,zoom:1}}
  assert.equal(validStoredLayout(layout,'F'),true)
  for(const bad of [{...layout,layoutRevision:-1},{...layout,viewport:{x:0,y:0,zoom:Infinity}},
    {...layout,nodePositions:{S0:{x:NaN,y:0}}},{...layout,fsmRef:'G'}])assert.equal(validStoredLayout(bad,'F'),false)
  assert.equal(semanticDigest(fsm),semanticDigest(fsm))
})
