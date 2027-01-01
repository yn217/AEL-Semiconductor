import assert from 'node:assert/strict'
import {caseEvidenceNavigation} from '../viewer/features/operation-combination/interaction-preview.mjs'

const link={requirementId:'REQ-1',artifact:'RTL-1',span:{startLine:4}}
const pattern={patternId:'VP-1',requirementId:'REQ-1',reviewState:'approved'}
const run={runId:'RUN-1',patternId:'VP-1',checkpointId:'CP-1',requirementId:'REQ-1',status:'fail'}
const result=caseEvidenceNavigation({expectations:[{sourceAnchorRefs:['A','B','A']}]},{
  anchors:{A:{artifact:'SPEC-1',span:{startLine:2}},B:{artifact:'SPEC-2',span:{startLine:1}}},
  relatedLinks:{A:{items:[link]},B:{items:[link]}},relatedPatterns:{A:[pattern],B:[pattern]},
  relatedEvidence:{A:[run],B:[run]}
})
assert.deepEqual(result.sources.map(s=>s.ref),['A','B'])
assert.deepEqual(result.links,[link])
assert.deepEqual(result.patterns,[pattern])
assert.deepEqual(result.runs,[run])
assert.deepEqual(caseEvidenceNavigation({expectations:[]},{}),{sources:[],links:[],patterns:[],runs:[]})
