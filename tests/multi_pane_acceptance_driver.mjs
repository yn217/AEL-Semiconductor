// Applies a JSON op list to viewer/components/multi-pane.mjs and prints every intermediate workspace as JSON.
import * as m from '../viewer/components/multi-pane.mjs'

const input = JSON.parse(await new Promise(ok => { let s = ''; process.stdin.on('data', d => s += d); process.stdin.on('end', () => ok(s)) }))
const key = m.tabKey
let ws = m.createWorkspace(input.workspace)
const log = []
for (const [op, ...a] of input.ops) {
  let res = {}
  if (op === 'swap') ws = m.swap(ws)
  else if (op === 'maximize') ws = m.maximize(ws, a[0])
  else if (op === 'restore') ws = m.restore(ws)
  else if (op === 'scroll') ws = m.scrollPane(ws, a[0], a[1])
  else if (op === 'pin') ws = m.setPinned(ws, a[0], key(a[1])).ws
  else if (op === 'follow') ws = m.setFollow(ws, a[0], a[1])
  else if (op === 'replace') { res = m.replaceActiveTab(ws, a[0], a[1]); ws = res.ws }
  else if (op === 'reveal') { res = m.applyReveal(ws, a[0], a[1], a[2]); ws = res.ws }
  else if (op === 'related') ws = m.setRelated(ws, a[0])
  else if (op === 'record') ws = m.recordHistory(ws, a[0])
  else if (op === 'step') { res = m.stepHistory(ws, a[0], ctx => !(input.missing || []).includes(ctx?.snapshotId)); ws = res.ws }
  else if (op === 'context') ws = m.changeContext(ws, a[0])
  else if (op === 'issue') ws = m.issueToken(ws, a[0], a[1])
  else if (op === 'accept') res = m.acceptResponse(ws, a[0])
  else if (op === 'retreat') {
    if (typeof m.retreatToTwo !== 'function') throw new Error('not-implemented: viewer/components/multi-pane.mjs has no retreatToTwo (docs/70 6.4)')
    ws = m.retreatToTwo(ws)
  }
  else if (op === 'layout') { res = m.applyLayout(ws, m.resolveLayout(a[0])); ws = res.ws }
  else if (op === 'select') ws = { ...ws, selection: a[0] }
  else throw new Error('unknown op ' + op)
  log.push({ op, res: { applied: res.applied, accepted: res.accepted, reason: res.reason, error: res.error, missing: res.missing }, ws })
}
process.stdout.write(JSON.stringify({ final: ws, log, keys: input.tabs ? input.tabs.map(key) : [] }))
