import assert from 'node:assert/strict'
import {cellDestination,pageRowDistance} from '../viewer/components/markdown-cell-navigation.mjs'

const lengths=[3,3,1,3,2,3]
assert.deepEqual(cellDestination(lengths,0,2,'PageDown',false,2),{row:2,column:0})
assert.deepEqual(cellDestination(lengths,5,2,'PageUp',false,2),{row:3,column:2})
assert.deepEqual(cellDestination(lengths,0,1,'PageUp',false,8),{row:0,column:1})
assert.equal(cellDestination(lengths,1,1,'PageDown',true),null)
const tops=[0,20,40,140,160,180]
assert.equal(pageRowDistance(tops.length,0,1,160,i=>tops[i]),3)
assert.equal(pageRowDistance(tops.length,5,-1,160,i=>tops[i]),3)
let measurements=0
assert.equal(pageRowDistance(100000,0,1,100,i=>{measurements++;return i*10}),9)
assert.ok(measurements<30,'page navigation should measure logarithmically')
console.log('markdown table page navigation: ok')
