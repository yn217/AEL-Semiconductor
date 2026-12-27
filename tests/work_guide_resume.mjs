import assert from 'node:assert/strict'
import { createWorkSessionStorage, resumePanes, resumeQuery } from '../viewer/components/work-guide.mjs'

const P = 'FIFO', F = 'profile-a', R = 'abc123'
const valid = 'project=FIFO&profile=profile-a&rev=abc123&req=REQ-FIFO-001&right=evidence&pattern=VP-FIFO-001-01&checkpoint=CP-02'
const query = value => resumeQuery(value, P, F, R)

assert.equal(query('#' + valid), '#' + valid)
assert.equal(query(valid), '#' + valid)
assert.equal(query('#project=FIFO&profile=profile-a&rev=abc123&req=REQ-FIFO-001&sl=12&sc=3&el=12&ec=9'),
  '#project=FIFO&profile=profile-a&rev=abc123&req=REQ-FIFO-001&sl=12&sc=3&el=12&ec=9')

assert.equal(query(valid.replace('project=FIFO', 'project=OTHER')), null, 'foreign project')
assert.equal(query(valid.replace('profile=profile-a', 'profile=b')), null, 'foreign profile')
assert.equal(query(valid.replace('rev=abc123', 'rev=old')), null, 'stale revision')
assert.equal(query(valid.replace('req=REQ-FIFO-001', 'req=req-fifo')), null, 'lowercase requirement id')
assert.equal(query(valid.replace('req=REQ-FIFO-001&', '')), null, 'missing requirement id')
assert.equal(query(valid + '&unknown=1'), null, 'unknown key')
assert.equal(query(valid.replace('right=evidence', 'right=script')), null, 'unknown right pane kind')
assert.equal(query(valid.replace('checkpoint=CP-02', 'checkpoint=CP 02')), null, 'space in checkpoint')
assert.equal(query('#' + valid + '&sl=0'), null, 'zero line number')
assert.equal(query('#' + valid + '&follow=0'), null, 'flag other than 1')
assert.equal(query('#' + valid + '&layout=side'), null, 'unknown layout')
assert.equal(query('x'.repeat(2049)), null, 'over-long hash')
assert.equal(query(undefined), null, 'missing value')
assert.equal(query(null), null, 'null value')

const hash = 'a'.repeat(64)
const panes = resumePanes({
  spec: { art: 'REQ-SPEC', hash, line: 14, offset: 4, x: 0, y: 320 },
  rtl: { art: 'RTL', hash, line: 50, offset: -2, x: 12, y: 800 },
  verification: { x: 0, y: 40 },
})
assert.deepEqual(panes.spec, { art: 'REQ-SPEC', hash, line: 14, offset: 4, x: 0, y: 320 })
assert.deepEqual(panes.rtl, { art: 'RTL', hash, line: 50, offset: -2, x: 12, y: 800 })
assert.deepEqual(panes.verification, { x: 0, y: 40 })

const bad = resumePanes({
  spec: { art: 'REQ-SPEC', hash: 'not-a-hash', line: 14, offset: 0, x: 0, y: 0 },
  rtl: { art: 'RTL', hash, line: 0, offset: 0, x: 0, y: 0 },
  verification: { x: -1, y: 0 },
  unknown: { x: 0, y: 0 },
})
assert.deepEqual(bad, {}, 'invalid pane entries are dropped')
assert.deepEqual(resumePanes(undefined), {})
assert.deepEqual(resumePanes({ spec: { art: 'REQ-SPEC', hash, line: 1, offset: 1e6, x: 0, y: 0 } }), {},
  'offset beyond the bound is dropped')

function memoryStorage() {
  const items = new Map()
  return { getItem: k => (items.has(k) ? items.get(k) : null), setItem: (k, v) => items.set(k, String(v)) }
}
const tabs = { left: { active: 'SPEC', tabs: [{ id: 'SPEC', file: { id: 'SPEC', hash: 'h' } }] }, right: { active: null, tabs: [] } }
const shared = memoryStorage(), tab = memoryStorage()
const sessions = createWorkSessionStorage(shared, tab, 'key', { project: P, profile: F, revision: R }, 'session-1')
assert.equal(sessions.write(valid, {}, tabs), true)
assert.deepEqual(sessions.latest().tabs, tabs, 'tabs survive the work session round trip')
assert.equal(sessions.write(valid, {}, 'not-an-object'), true)
assert.equal(sessions.latest().tabs, null, 'non-object tab state is dropped')

console.log('PASS: work guide resume query, pane validation, and tab round trip')
