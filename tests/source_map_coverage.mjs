import assert from 'node:assert/strict'
import {sourceMapCoverage} from '../viewer/features/spec-rtl/source-window.mjs'

const cache=new Map([
  ['A/1/5',new Set([1,3,5])],['A/5/4',new Set([5,7,8])],
  ['A/11/3',new Set([12])],['B/8/4',new Set([9])]
])
const result=sourceMapCoverage(cache,'A',3,12)
assert.deepEqual([...result.lines],[3,5,7,8,12])
assert.deepEqual(result.missing,[[9,11],[14,15]])
assert.deepEqual(sourceMapCoverage(cache,'C',2,3).missing,[[2,5]])
assert.deepEqual(sourceMapCoverage(cache,'A',1,8).missing,[])
console.log('Source map coverage: PASS')
