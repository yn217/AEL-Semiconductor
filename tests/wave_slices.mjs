import assert from 'node:assert/strict'
import {declaredRange,parseWaveSlice,sliceWaveValue,projectWaveSlices} from '../viewer/features/waveform/wave-slices.mjs'

const descending=declaredRange('top.data[7:4]',4)
const ascending=declaredRange('top.data[0:3]',4)
assert.deepEqual(descending,{left:7,right:4})
assert.deepEqual(ascending,{left:0,right:3})
assert.equal(declaredRange('top.data[7:4]',8),null)
assert.deepEqual(declaredRange('top.data',4),{left:3,right:0})
const high=parseWaveSlice('[7:6]',descending)
const low=parseWaveSlice('[2:3]',ascending)
assert.equal(sliceWaveValue('1010',4,high),'10')
assert.equal(sliceWaveValue('1010',4,low),'10')
assert.equal(sliceWaveValue('x1',4,high),'xx')
assert.equal(sliceWaveValue('1',4,high),'00')
assert.equal(sliceWaveValue(null,4,high),null)
assert.equal(parseWaveSlice('[6:7]',descending),null)
assert.equal(parseWaveSlice('[4:2]',ascending),null)
assert.equal(parseWaveSlice('[2000:0]',{left:2000,right:0}),null)
const wave={signals:[{id:1,name:'top.data[7:4]',width:4,initial:'0000',
  changes:[['1','0001'],['2','1001'],['3','1010']],validBefore:'9'}]}
const projected=projectWaveSlices(wave,new Map([[1,high]]))
assert.equal(projected.signals[0].name,'top.data[7:6]')
assert.deepEqual(projected.signals[0].changes,[['2','10']])
assert.equal(projected.signals[0].validBefore,'9')
assert.equal(wave.signals[0].width,4)
console.log('Wave slices: PASS')
