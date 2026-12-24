import assert from 'node:assert/strict'
import {cellDestination} from '../viewer/components/markdown-cell-navigation.mjs'
import {markdownTableRows} from '../viewer/rendering/markdown-line.js'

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
assert.deepEqual([...markdownTableRows(['| x | y |','| z | w |'],550,new Set(),new Set(),'',{table:true,previousCells:2})],[550,551])
assert.deepEqual([...markdownTableRows(['| --- | --- |','| x | y |'],2,new Set(),new Set(),'',{table:false,previousCells:2})],[2,3])
assert.deepEqual([...markdownTableRows(['| x | y |'],550,new Set(),new Set(),'',{table:false,previousCells:2})],[])
console.log('Markdown cell navigation: PASS')
