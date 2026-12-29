import assert from 'node:assert/strict'
import {decisionEvidenceTarget,decisionSelectionContext} from '../viewer/features/decision-table/decision-preview.mjs'

const snapshot={snapshotId:'s1',profileId:'p1',projectId:'project'}
const page={snapshotId:'s1',profileId:'p1',projectId:'project'}
const target={artifact:'RTL-1',span:{startLine:3,startColumn:1,endLine:3,endColumn:8},
  relatedIds:['REQ-1'],search:true}
assert.deepEqual(decisionEvidenceTarget(page,snapshot,target),{...target,
  sourceContext:{snapshotId:'s1',profileId:'p1',projectId:'project'}})
assert.equal(decisionEvidenceTarget({...page,snapshotId:'s2'},snapshot,target),null)
assert.equal(decisionEvidenceTarget({...page,profileId:'p2'},snapshot,target),null)
assert.equal(decisionEvidenceTarget({...page,projectId:'other'},snapshot,target),null)
assert.equal(decisionEvidenceTarget({...page,projectId:null},snapshot,target),null)
assert.equal(decisionEvidenceTarget(page,snapshot,{artifact:'RTL-1'}),null)
assert.equal(decisionEvidenceTarget(null,snapshot,target),null)
const selection={...page,tableId:'DT',previewDigest:'D1',reviewDigest:'R1'}
assert.ok(decisionSelectionContext(selection))
assert.notEqual(decisionSelectionContext(selection),decisionSelectionContext({...selection,reviewDigest:'R2'}))
assert.notEqual(decisionSelectionContext(selection),decisionSelectionContext({...selection,tableId:'OTHER'}))
assert.equal(decisionSelectionContext({...selection,tableId:null}),null)
console.log('Decision evidence context: PASS')
