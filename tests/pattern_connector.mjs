import assert from 'node:assert/strict'
import {patternConnectorPaths,boundedPatternCandidates} from '../viewer/rendering/link-overlay.js'

const a={left:0,right:100,top:0,bottom:200}
const b={left:120,right:220,top:0,bottom:200}
const sources=[{x:90,y:30},{x:90,y:80}]
const target={x:120,y:100}
assert.deepEqual(patternConnectorPaths(sources,target,a,b,false,true),
  ['M90 30 H110 V100 H120','M90 80 H114 V100 H120'])
assert.deepEqual(patternConnectorPaths(sources,target,b,a,false,true),[])
assert.equal(patternConnectorPaths(sources,target,a,{...b,top:220,bottom:420},true,true).length,2)

let visited=0
function* manyCandidates(){
  for(let i=0;i<100000;i++){visited++;yield i}
}
const bounded=boundedPatternCandidates(manyCandidates())
assert.equal(bounded.length,257)
assert.equal(visited,257)
assert.equal(bounded.at(-1),256)
assert.deepEqual(boundedPatternCandidates([]),[])
