import test from 'node:test'
import assert from 'node:assert/strict'
import {createSelectionContext} from '../viewer/state/selection-context.mjs'

test('pane cache follows its target and kind independently of the primary selection',()=>{
  const context=createSelectionContext({project:'P',profile:'F',revisionId:'S'})
  context.select('Requirement','REQ-1')
  context.pane('rtl','Artifact','RTL-A')
  const a=context.begin('rtl',{pane:'rtl',scope:'read'})
  assert.equal(context.finish(a,'ok',{file:'A'}),true)
  context.pane('rtl','Artifact','RTL-B')
  const b=context.begin('rtl',{pane:'rtl',scope:'read'})
  assert.equal(context.view('rtl').data,undefined)
  assert.equal(context.finish(b,'ok',{file:'B'}),true)
  context.pane('rtl','Artifact','RTL-A')
  context.begin('rtl',{pane:'rtl',scope:'read'})
  assert.deepEqual(context.view('rtl').data,{file:'A'})
  context.pane('rtl','RTLAnchor','RTL-A')
  context.begin('rtl',{pane:'rtl',scope:'read'})
  assert.equal(context.view('rtl').data,undefined)
  context.pane('rtl','UnknownKind','RTL-B')
  assert.equal(context.value().panes.rtl.kind,'RTLAnchor')
})
