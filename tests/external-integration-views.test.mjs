import test from 'node:test'
import assert from 'node:assert/strict'
import {diagramOverlay, timingDraft} from '../viewer/features/external-integration-views.mjs'

test('only registered diagram elements get overlay highlights', () => {
  const mapped = ['top.u0', 'top.u1']
  assert.deepEqual(diagramOverlay(mapped, ['top.u1', 'ghost', 'top.u1']),
    {highlights:['top.u1'], unsupported:['ghost']})
  assert.deepEqual(mapped, ['top.u0', 'top.u1'])
})

test('timing drafts retain signal, domain and provenance independently', () => {
  const a = timingDraft({signalId:'S1', domainId:'clkA', cycle:'2', value:'1', series:'expected'})
  const b = timingDraft({signalId:'S1', domainId:'clkB', cycle:'2', value:'0', series:'observed'})
  assert.notEqual(a.domainId, b.domainId)
  assert.equal(a.series, 'expected')
  assert.equal(b.series, 'observed')
  for (const bad of [{domainId:''}, {cycle:'1.5'}, {cycle:'-1'}, {series:'unknown'}, {signalId:''}])
    assert.throws(() => timingDraft({...a, ...bad}))
})
