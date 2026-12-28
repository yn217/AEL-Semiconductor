import assert from 'node:assert/strict'
import {previewSegments,previewLayers,createComparisonPreviewCache} from '../viewer/features/spec-rtl/candidate-compare.mjs'

const span={startLine:3,startColumn:2,endLine:5,endColumn:3}
assert.deepEqual(previewSegments('甲😀乙',3,span),['甲','😀乙',''])
assert.deepEqual(previewSegments('甲😀乙',4,span),['','甲😀乙',''])
assert.deepEqual(previewSegments('甲😀乙',5,span),['','甲😀','乙'])
assert.deepEqual(previewSegments('甲😀乙',6,span),['甲😀乙','',''])
assert.deepEqual(previewSegments('甲😀乙',3,{...span,endLine:3,endColumn:3}),['甲','😀','乙'])
assert.deepEqual(previewSegments('甲😀乙',3,{...span,startColumn:5001,endLine:3,endColumn:5003},5000),['甲','😀乙',''])
assert.deepEqual(previewSegments('甲😀乙',3,{...span,startColumn:4990,endLine:3,endColumn:4995},5000),['','','甲😀乙'])
const primary={startLine:2,startColumn:3,endLine:2,endColumn:5}
const other={startLine:2,startColumn:2,endLine:3,endColumn:2}
assert.deepEqual(previewLayers('甲😀乙丙丁',2,primary,[other]),[
  {layer:'plain',text:'甲'},{layer:'secondary',text:'😀'},
  {layer:'primary',text:'乙丙'},{layer:'secondary',text:'丁'}])
assert.deepEqual(previewLayers('甲😀乙',3,primary,[other]),[
  {layer:'secondary',text:'甲'},{layer:'plain',text:'😀乙'}])
assert.deepEqual(previewLayers('甲😀乙',2,{...primary,startColumn:5001,endColumn:5003},
  [{...other,startColumn:5000,endLine:2,endColumn:5004}],5000),[
  {layer:'secondary',text:'甲'},{layer:'primary',text:'😀乙'}])
assert.deepEqual(previewLayers('abc',2,null,[{startLine:1,startColumn:1,endLine:2,endColumn:1}]),
  [{layer:'plain',text:'abc'}])
const cache=createComparisonPreviewCache({maxPages:2,maxBytes:100})
const preview=text=>({rows:[text],truncated:[]})
cache.set('spec:hash1:1',preview('仕様'))
cache.set('rtl:hash1:1',preview('RTL'))
assert.equal(cache.get('spec:hash1:1').rows[0],'仕様')
cache.set('rtl:hash2:1',preview('new'))
assert.equal(cache.get('rtl:hash1:1'),undefined)
assert.equal(cache.get('rtl:hash2:1').rows[0],'new')
cache.set('oversize',preview('x'.repeat(100)))
assert.equal(cache.get('oversize'),undefined)
cache.set('spec:hash1:1',preview('updated'))
assert.equal(cache.get('spec:hash1:1').rows[0],'updated')
console.log('Candidate preview spans: PASS')
