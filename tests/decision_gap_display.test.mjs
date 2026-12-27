import assert from 'node:assert/strict'
import {gapLabel, priorityWarning} from '../viewer/features/decision-table/decision-preview.mjs'

assert.equal(gapLabel({specificationState:'unknown', gapKind:'evidence_unconfirmed', matchedRuleIds:[]}),
  '規則なし・欠落候補')
assert.equal(gapLabel({specificationState:'needs_review', gapKind:'evidence_unconfirmed', matchedRuleIds:['R1']}),
  '根拠未確認')
assert.equal(gapLabel({specificationState:'conflict', gapKind:'conflict', matchedRuleIds:['R1','R2']}), '競合')
assert.match(priorityWarning([{priority:2, priorityAnchorRefs:[]}, {priority:1, priorityAnchorRefs:['A']}]), /根拠が不足/)
assert.match(priorityWarning([{priority:null}]), /未指定/)
assert.match(priorityWarning([{priority:2, priorityAnchorRefs:['A']}]), /同順位/)
