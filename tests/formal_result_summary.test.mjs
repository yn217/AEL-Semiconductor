import test from 'node:test'
import assert from 'node:assert/strict'
import {formalResultSummary} from '../viewer/features/verification-plan/formal-verification.mjs'
test('bounded UNSAT is described only within its recorded bound',()=>{
  const value=formalResultSummary({result:'UNSAT',interpretation:'NO_COUNTEREXAMPLE_WITHIN_BOUND'},{mode:'BMC',bound:12})
  assert.equal(value.meaning,'指定 bound 内で反例なし')
  assert.equal(value.scope,'BMC · bound 12')
})
test('raw SAT or unknown status never establishes property correctness',()=>{
  assert.equal(formalResultSummary({result:'SAT'}).meaning,'意味は未判定です')
  assert.equal(formalResultSummary({result:'TIMEOUT',interpretation:'UNDECIDED'}).meaning,'未判定')
})
test('bounded reachability is presented as a target, not a counterexample',()=>{
  const value=formalResultSummary({result:'SAT',interpretation:'BOUNDED_TARGET_REACHED'},{mode:'BMC',bound:4})
  assert.equal(value.meaning,'指定 bound 内で対象に到達')
  assert.equal(value.scope,'BMC · bound 4')
})
test('over-approximation witness requires source replay',()=>{
  const value=formalResultSummary({result:'SAT',applicability:{usage:'NEEDS_SOURCE_REPLAY'}})
  assert.equal(value.applicability,'原文での再評価が必要')
  assert.equal(formalResultSummary({result:'UNSAT'}).applicability,'変換の適用性は未確認')
})
