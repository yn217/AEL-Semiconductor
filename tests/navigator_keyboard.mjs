import assert from 'node:assert/strict'
import {navigatorKeyAction as move,navigatorFocusIndex} from '../viewer/components/navigator-keyboard.mjs'

const rows=[{depth:0},{depth:1},{depth:2},{depth:1}]
assert.deepEqual(move('ArrowRight',0,rows,{hasChildren:true,expanded:false}),{action:'toggle'})
assert.deepEqual(move('ArrowRight',0,rows,{hasChildren:true,expanded:true}),{action:'focus',index:1})
assert.deepEqual(move('ArrowLeft',2,rows),{action:'focus',index:1})
assert.deepEqual(move('ArrowLeft',1,rows,{hasChildren:true,expanded:true}),{action:'toggle'})
assert.deepEqual(move('PageDown',0,rows,{pageRows:2}),{action:'focus',index:2})
assert.deepEqual(move('End',0,rows),{action:'focus',index:3})
assert.deepEqual(move('b',1,rows),{action:'bookmark'})
assert.deepEqual(move('Enter',1,rows),{action:'open'})
assert.equal(move('ArrowLeft',0,rows,{tree:false}),null)
assert.deepEqual(move('ArrowDown',3,rows,{hasNext:true}),{action:'page',direction:1})
assert.deepEqual(move('ArrowUp',0,rows,{hasPrevious:true}),{action:'page',direction:-1})
assert.deepEqual(move('PageDown',2,rows,{pageRows:2,hasNext:true}),{action:'page',direction:1})
assert.equal(navigatorFocusIndex(['a','b','c'],'b',0),1)
assert.equal(navigatorFocusIndex(['a','c'],'b',1),1)
assert.equal(navigatorFocusIndex(['a'],'b',9),0)
assert.equal(navigatorFocusIndex([], 'b', 1),-1)
assert.equal(navigatorFocusIndex(['a','b'],null,0,-1),1)
assert.equal(navigatorFocusIndex(['a','b'],null,0),-1)
console.log('navigator keyboard: ok')
