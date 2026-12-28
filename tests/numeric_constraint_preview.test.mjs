import test from 'node:test'
import assert from 'node:assert/strict'
import {numericConstraintPreview as preview} from '../viewer/features/spec-rtl/numeric-constraint-preview.mjs'

test('exact signed and unsigned ranges preserve zero',()=>{
  const base={width:'8',unit:'byte',boundsUnit:'byte',min:'0',max:'255'}
  const unsigned=preview({...base,signedness:'unsigned'})
  assert.deepEqual(unsigned.range,{min:'0',max:'255'})
  assert.equal(unsigned.errors.length,0)
  assert.match(unsigned.candidate,/下限 0/)
  assert.deepEqual(preview({...base,signedness:'signed',min:'-128',max:'127'}).range,{min:'-128',max:'127'})
  assert.ok(preview({...base,signedness:'signed'}).errors.length)
})

test('overflow, fractions and unit mismatch cannot be inserted',()=>{
  const base={width:'8',signedness:'unsigned',unit:'byte',boundsUnit:'byte',min:'0',max:'256'}
  for(const patch of [{},{max:'1.5'},{max:'1',min:'2'},{max:'1',boundsUnit:'bit'},{width:'0'}])
    assert.equal(preview({...base,...patch}).candidate,null)
  const unknown=preview({...base,max:'256',boundsUnit:''})
  assert.ok(unknown.notes.length)
  assert.ok(unknown.candidate)
})
