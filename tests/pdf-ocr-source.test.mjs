import assert from 'node:assert/strict'
import {matchesOcrSource} from '../viewer/components/original-pdf.mjs'

const hash='a'.repeat(64), snapshot='b'.repeat(64)
const result={snapshotId:snapshot,page:2,sourceHash:hash,origin:'local_ocr',reviewState:'needs_review'}
assert.equal(matchesOcrSource(result,snapshot,2,hash),true)
for(const change of [{page:3},{sourceHash:'c'.repeat(64)},{snapshotId:'old'},{reviewState:'approved'}])
  assert.equal(matchesOcrSource({...result,...change},snapshot,2,hash),false)
assert.equal(matchesOcrSource(result,snapshot,2,null),false)
