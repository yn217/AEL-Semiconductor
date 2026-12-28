import test from 'node:test'
import assert from 'node:assert/strict'
import {witnessReplayLabel} from '../viewer/features/verification-plan/formal-verification.mjs'

test('witness display distinguishes replay outcomes',()=>{
  assert.match(witnessReplayLabel({replay:'CONFIRMED'}),/確認済み/)
  assert.match(witnessReplayLabel({replay:'MISMATCH'}),/結論は無効/)
  assert.match(witnessReplayLabel({replay:'UNKNOWN'}),/未判定/)
  assert.match(witnessReplayLabel({}),/未取得/)
})
