import assert from 'node:assert/strict'
import {previewSegments} from '../viewer/candidate-compare.mjs'

const span={startLine:3,startColumn:2,endLine:5,endColumn:3}
assert.deepEqual(previewSegments('甲😀乙',3,span),['甲','😀乙',''])
assert.deepEqual(previewSegments('甲😀乙',4,span),['','甲😀乙',''])
assert.deepEqual(previewSegments('甲😀乙',5,span),['','甲😀','乙'])
assert.deepEqual(previewSegments('甲😀乙',6,span),['甲😀乙','',''])
assert.deepEqual(previewSegments('甲😀乙',3,{...span,endLine:3,endColumn:3}),['甲','😀','乙'])
assert.deepEqual(previewSegments('甲😀乙',3,{...span,startColumn:5001,endLine:3,endColumn:5003},5000),['甲','😀乙',''])
assert.deepEqual(previewSegments('甲😀乙',3,{...span,startColumn:4990,endLine:3,endColumn:4995},5000),['','','甲😀乙'])
console.log('Candidate preview spans: PASS')
