import assert from 'node:assert/strict'
import {tabKeyTarget, focusIfIdle, returnFocus, setStatus} from '../viewer/accessibility.mjs'

assert.equal(tabKeyTarget('ArrowRight', 2, 3), 0)
assert.equal(tabKeyTarget('ArrowLeft', 0, 3), 2)
assert.equal(tabKeyTarget('Home', 2, 3), 0)
assert.equal(tabKeyTarget('End', 0, 3), 2)
assert.equal(tabKeyTarget('Enter', 0, 3), null)
assert.equal(tabKeyTarget('ArrowRight', -1, 3), null)
assert.equal(tabKeyTarget('ArrowRight', 0, 0), null)
assert.equal(tabKeyTarget('ArrowRight', 3, 3), null)

const body = {}
const element = () => ({focused: 0, isConnected: true, closest: () => null, focus() { this.focused++ }})
{
  const other = element(), target = element()
  assert.equal(focusIfIdle(target, {activeElement: other, body, documentElement: {}}), false)
  assert.equal(target.focused, 0)
  assert.equal(focusIfIdle(target, {activeElement: body, body, documentElement: {}}), true)
  assert.equal(target.focused, 1)
}
{
  const opener = element(), inside = element(), elsewhere = element()
  const popup = {contains: e => e === inside}
  assert.equal(returnFocus(opener, popup, {activeElement: inside, body}), true)
  assert.equal(returnFocus(opener, popup, {activeElement: body, body}), true)
  assert.equal(returnFocus(opener, popup, {activeElement: elsewhere, body}), false)
  assert.equal(opener.focused, 2)
  opener.isConnected = false
  assert.equal(returnFocus(opener, popup, {activeElement: body, body}), false)
  assert.equal(returnFocus(null, popup, {activeElement: body, body}), false)
}
{
  const attrs = {}, region = {textContent: '', setAttribute: (k, v) => { attrs[k] = v }}
  assert.equal(setStatus(region, '', {loading: true}), false)
  assert.equal(attrs['aria-busy'], 'true')
  assert.equal(setStatus(region, '3 件'), true)
  assert.equal(attrs['aria-busy'], 'false')
  assert.equal(setStatus(region, '3 件'), false)
  assert.equal(setStatus(region, '4 件'), true)
  assert.equal(region.textContent, '4 件')
}
console.log('accessibility helpers ok')
