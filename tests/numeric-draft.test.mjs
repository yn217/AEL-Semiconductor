import test from 'node:test'
import assert from 'node:assert/strict'
import {numericDraft} from '../viewer/features/gap-review/numeric-draft.mjs'

test('integer boundaries and units are checked without rounding',()=>{
  const base={signal:'data',width:'8',signed:'signed',unit:'count',value:'-128'}
  assert.equal(numericDraft(base).lower,'-128')
  assert.equal(numericDraft(base).upper,'127')
  assert.equal(numericDraft({...base,value:'128'}).candidate,null)
  assert.equal(numericDraft({...base,min:'0',max:'10',limitUnit:'bytes'}).candidate,null)
  assert.equal(numericDraft({...base,width:'256',signed:'unsigned',value:'0'}).upper,String((1n<<256n)-1n))
  assert.throws(()=>numericDraft({...base,value:'1.5'}))
})
