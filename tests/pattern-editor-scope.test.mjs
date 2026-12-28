import test from 'node:test'
import assert from 'node:assert/strict'
import {createEditorSession,validateEditorSession} from '../viewer/features/verification-plan/pattern-editor-commands.mjs'
import {editorReviewMetadata} from '../viewer/features/verification-plan/pattern-editor.mjs'

const pattern={kind:'VerificationPattern',id:'VP',revision:1,profiles:['P'],requirements:['R'],
  stimulus:[{id:'ST-01',event:'edge',action:'read',repeat:1}],
  expected:[{id:'CP-01',stimulusRef:'ST-01',expected:'empty',observables:['count'],obligationRefs:['OB']}]}
const context={snapshotId:'S',profileId:'P'}
const catalogs={obligations:{OB:{requirementId:'R',profileId:'P'}},requirements:new Set(['R'])}

test('review rejects another context, missing profile and missing obligations',()=>{
  const session=createEditorSession(pattern,{revision:1,context})
  assert.deepEqual(validateEditorSession(session,{revision:1,context,...catalogs}),[])
  assert.ok(validateEditorSession(session,{revision:1,context:{snapshotId:'S',profileId:'Q'},...catalogs})
    .some(d=>d.ruleId==='CONTEXT-001'))
  assert.ok(validateEditorSession(session,{revision:1,context:{snapshotId:'S',profileId:'Q'},...catalogs})
    .some(d=>d.ruleId==='PROFILE-001'))
  assert.ok(validateEditorSession(session,{revision:2,context,...catalogs,obligations:null})
    .some(d=>d.ruleId==='REF-UNKNOWN'))
})

test('changed stimulus invalidates a previously approved checker link',()=>{
  const session=createEditorSession(pattern,{revision:1,context})
  const traces=[{id:'TR',relation:'observed_by',reviewState:'approved',from:{id:'VP',fieldId:'CP-01'}}]
  assert.equal(editorReviewMetadata(session,traces).checkers['CP-01'],'承認リンクあり')
  session.draft.stimulus[0].action='write'
  assert.equal(editorReviewMetadata(session,traces).checkers['CP-01'],'要再確認')
  assert.equal(session.base.stimulus[0].action,'read')
})
