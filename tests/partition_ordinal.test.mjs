import test from 'node:test'
import assert from 'node:assert/strict'
import {validPartitionOrdinal} from '../viewer/features/verification-plan/verification-plan.mjs'

test('partition seeks preserve exact decimal boundaries',()=>{
  const total='90071992547409931234567890'
  assert.equal(validPartitionOrdinal('90071992547409931234567889',total),true)
  for(const invalid of [total,'-1','01','1.0','1e3','',' 1','9'.repeat(257)])
    assert.equal(validPartitionOrdinal(invalid,total),false,invalid)
  assert.equal(validPartitionOrdinal('0','1'),true)
  assert.equal(validPartitionOrdinal('0','0'),false)
})
