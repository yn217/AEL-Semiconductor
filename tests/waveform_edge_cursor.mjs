import assert from 'node:assert/strict'
import {evaluateWaveEdge} from '../viewer/features/waveform/waveform-values.mjs'
const signals=[{id:1,initial:'0',changes:[[5,'1']]},{id:2,name:'data',initial:'x',changes:[[5,'z']]}]
assert.equal(evaluateWaveEdge(signals,1,5,0,10).edge,'rise')
assert.deepEqual(evaluateWaveEdge(signals,1,5,0,10).values[1],{id:2,name:'data',pre:'x',post:'z'})
assert.equal(evaluateWaveEdge(signals,1,0,0,10).status,'unknown')
signals[0].changes.push([5,'0'])
assert.equal(evaluateWaveEdge(signals,1,5,0,10).status,'unknown')
let reads=0
const burst=new Proxy(Array.from({length:100000},()=>[5,'1']),{get(target,key,receiver){
  if(/^\d+$/.test(String(key)))reads++
  return Reflect.get(target,key,receiver)
}})
assert.equal(evaluateWaveEdge([{id:1,initial:'0',changes:burst}],1,5,0,10).status,'unknown')
assert.ok(reads<100,`Expected logarithmic edge lookup, got ${reads}`)
