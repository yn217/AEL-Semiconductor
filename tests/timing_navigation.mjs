import assert from 'node:assert/strict'
import {timingNavigation} from '../viewer/features/operation-combination/timing-navigation.mjs'

const points=[[0,0],[0,10],[0,20],[2,3],[2,12],[7,10],[9,1]].map(([row,col])=>({el:`${row}:${col}`,row,col}))
const nav=timingNavigation(points)
assert.equal(nav.destination('0:10','ArrowRight'),'0:20')
assert.equal(nav.destination('0:10','ArrowLeft'),'0:0')
assert.equal(nav.destination('0:10','ArrowDown'),'2:12')
assert.equal(nav.destination('2:12','ArrowDown'),'7:10')
assert.equal(nav.destination('7:10','PageUp',{pageRows:2}),'0:10')
assert.equal(nav.destination('0:10','End'),'0:20')
assert.equal(nav.destination('0:10','End',{control:true}),'9:1')
assert.equal(nav.destination('0:0','ArrowUp'),null)
assert.equal(nav.destination('unknown','Home'),null)
assert.equal(nav.destination('0:0','ArrowRight',{control:true}),null)
console.log('timing navigation: ok')
