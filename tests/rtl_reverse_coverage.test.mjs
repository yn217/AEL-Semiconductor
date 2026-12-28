import assert from 'node:assert/strict'
import test from 'node:test'
import {reverseCoverageLabel,reverseLinkLabel} from '../viewer/features/spec-rtl/rtl-signal-compare.mjs'

test('completed syntax search does not imply specification absence',()=>{
  assert.match(reverseCoverageLabel({status:'COMPLETE_WITHIN_SCOPE'}),/仕様全体の探索は未実施/)
  assert.match(reverseLinkLabel({linkSearchState:'NO_REGISTERED_OVERLAP'}),/仕様不存在は未確認/)
})
test('incomplete or truncated results stay visible',()=>{
  assert.match(reverseCoverageLabel({status:'INCOMPLETE',reasons:['parser_diagnostics']}),/未完了.*parser_diagnostics/)
  assert.match(reverseLinkLabel({linkSearchState:'PARTIAL_LINKS'}),/一部.*未完了/)
  assert.match(reverseLinkLabel({}),/未完了/)
  assert.match(reverseLinkLabel({linkSearchState:'REGISTERED_OVERLAPS'}),/意味一致は未判定/)
})
