import assert from 'node:assert/strict'
import {matrixKeyboardDestination as next} from '../viewer/features/operation-combination/interaction-preview.mjs'
const cells=[{row:0,col:0},{row:0,col:1,disabled:true},{row:0,col:2},{row:1,col:0},{row:2,col:0}]
assert.equal(next(cells,cells[0],'ArrowRight'),cells[2])
assert.equal(next(cells,cells[0],'ArrowDown'),cells[3])
assert.equal(next(cells,cells[4],'ArrowUp'),cells[3])
assert.equal(next(cells,cells[3],'Home',true),cells[0])
assert.equal(next(cells,cells[3],'End',true),cells[4])
assert.equal(next(cells,cells[2],'ArrowRight'),null)
