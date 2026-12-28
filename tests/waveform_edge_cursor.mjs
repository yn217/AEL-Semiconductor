import assert from 'node:assert/strict'
import {evaluateWaveEdge} from '../viewer/features/waveform/waveform-values.mjs'
const signals=[{id:1,initial:'0',changes:[[5,'1']]},{id:2,name:'data',initial:'x',changes:[[5,'z']]}]
assert.equal(evaluateWaveEdge(signals,1,5,0,10).edge,'rise')
assert.deepEqual(evaluateWaveEdge(signals,1,5,0,10).values[1],{id:2,name:'data',pre:'x',post:'z'})
assert.equal(evaluateWaveEdge(signals,1,0,0,10).status,'unknown')
signals[0].changes.push([5,'0'])
assert.equal(evaluateWaveEdge(signals,1,5,0,10).status,'unknown')
