import test from 'node:test'
import assert from 'node:assert/strict'
import {setInlineFeedback} from '../viewer/components/inline-feedback.mjs'

test('feedback distinguishes errors from status updates without interpreting HTML', () => {
  const attrs={}, classes=new Set()
  const el={dataset:{}, classList:{add:c=>classes.add(c)}, setAttribute:(k,v)=>attrs[k]=v}
  setInlineFeedback(el,'error','<failed>')
  assert.equal(attrs.role,'alert')
  assert.equal(el.dataset.feedbackKind,'error')
  assert.equal(el.textContent,'失敗 · <failed>')
  setInlineFeedback(el,'success','保存しました')
  assert.equal(attrs.role,'status')
  assert.ok(classes.has('inline-feedback'))
  assert.throws(()=>setInlineFeedback(el,'approved','x'),TypeError)
})
