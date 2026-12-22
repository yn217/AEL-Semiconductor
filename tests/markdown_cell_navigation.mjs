import assert from 'node:assert/strict'
import {cellDestination} from '../viewer/markdown-cell-navigation.mjs'

const rows=[3,2,4]
assert.deepEqual(cellDestination(rows,0,1,'ArrowRight'),{row:0,column:2})
assert.deepEqual(cellDestination(rows,0,2,'ArrowDown'),{row:1,column:1})
assert.deepEqual(cellDestination(rows,1,1,'ArrowDown'),{row:2,column:1})
assert.deepEqual(cellDestination(rows,1,1,'ArrowUp'),{row:0,column:1})
assert.deepEqual(cellDestination(rows,0,0,'ArrowLeft'),{row:0,column:0})
assert.deepEqual(cellDestination(rows,1,1,'Home'),{row:1,column:0})
assert.deepEqual(cellDestination(rows,1,1,'End',true),{row:2,column:3})
assert.deepEqual(cellDestination(rows,2,3,'Home',true),{row:0,column:0})
assert.equal(cellDestination([],0,0,'Tab'),null)
assert.equal(cellDestination(rows,0,0,'Tab'),null)
console.log('Markdown cell navigation: PASS')
