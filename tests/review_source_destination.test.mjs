import assert from 'node:assert/strict'
import {reviewSourceDestination} from '../viewer/features/gap-review/review.js'

const current={resolved:true,artifactId:'SPEC-1',hash:'new'}
const anchor={artifact:'SPEC-1',valid:true,snapshot:{span:{startLine:4}}}
const file={id:'SPEC-1',hash:'new'}
assert.deepEqual(reviewSourceDestination(current,anchor,file),{
  artifact:'SPEC-1',hash:'new',span:{startLine:4},search:true
})
assert.equal(reviewSourceDestination({...current,resolved:false},anchor,file),null)
assert.equal(reviewSourceDestination(current,{...anchor,valid:false},file),null)
assert.equal(reviewSourceDestination(current,anchor,{...file,hash:'old'}),null)
assert.equal(reviewSourceDestination(current,{...anchor,artifact:'OTHER'},file),null)
