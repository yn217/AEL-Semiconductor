import assert from 'node:assert/strict'
import { renderUvmEnvironment, acceptUvmEnvironmentResponse } from '../viewer/features/contracts/uvm-environment.mjs'

class El {
  constructor(tag) { this.tag = tag; this.dataset = {}; this.style = {}; this.children = []; this.textContent = ''; this.value = '' }
  append(...c) { this.children.push(...c) }
  replaceChildren() { this.children = [] }
  setAttribute(name, value) { this[name] = value }
  all(pred, out = []) { for (const c of this.children) { if (pred(c)) out.push(c); c.all(pred, out) } return out }
}
const doc = { createElement: t => new El(t) }
const span = { startLine: 5, startColumn: 1, endLine: 9, endColumn: 4 }
const tree = [{ classId: 'p.env', instanceName: null, quality: 'static_candidate', span, children: [
  { classId: 'p.agent', instanceName: 'agt', quality: 'static_candidate', span, children: [] },
  { classId: null, instanceName: 'x', declaredType: 'ext_pkg::thing', quality: 'unknown', span, children: [] }] }]
const view = (over = {}) => ({ state: 'ready', snapshotId: 's1', profileId: 'p', sourceId: 'ART', status: 'ok', reason: null,
  static: { tree, classes: [
    { id: 'p.env', name: 'env', phases: [{ name: 'build_phase' }], span },
    { id: 'p.agent', name: 'agent', phases: [], span }],
  connections: [{ owner: 'p.env', fromPort: 'agt.ap', toPort: 'sb.imp', phase: 'connect_phase', span }], constructions: [] },
  runtime: { status: 'unknown', reason: 'run_required', components: [], connections: [], checkpoints: [] }, ...over })

const run = (v, state, extra = {}) => {
  const host = new El('div')
  const jumps = []
  renderUvmEnvironment(doc, host, v, state, { current: 's1', source: 'ART', jump: s => jumps.push(s), ...extra })
  return { host, jumps }
}
const q = (host, f) => host.all(e => f(e))
const field = (host, name) => q(host, e => e.dataset.field === name)[0]?.textContent

// static tab: tree nodes are candidates; actual type and checkpoints are 未判定
{
  const { host } = run(view(), { tab: 'static', selected: null })
  assert.equal(q(host, e => e.dataset.node !== undefined).length, 3)
  assert.ok(q(host, e => e.dataset.node !== undefined && e.dataset.quality === 'static_candidate').every(e => e.textContent.includes('候補')))
  assert.equal(q(host, e => e.dataset.empty === 'true').length, 1)
}

// selecting a static node shows declared type, phase, candidate connection; actual type is not a value
{
  let picked
  const first = run(view(), { tab: 'static', selected: null }, { onSelect: s => { picked = s } })
  q(first.host, e => e.dataset.node !== undefined)[0].onclick()
  const { host, jumps } = run(view(), { tab: 'static', selected: picked })
  assert.equal(field(host, 'declared'), '宣言型: p.env')
  assert.match(field(host, 'actual'), /未判定/)
  assert.equal(field(host, 'phase'), 'phase: build_phase')
  assert.match(field(host, 'checkpoint'), /未判定/)
  assert.equal(q(host, e => e.dataset.row === 'connection').length, 1)
  q(host, e => e.dataset.jump === 'source')[0].onclick()
  assert.deepEqual(jumps, [{ sourceId: 'ART', ...span }])
}

// unresolved type node: declared type text shown, never a resolved class
{
  let picked
  const first = run(view(), { tab: 'static', selected: null }, { onSelect: s => { picked = s } })
  q(first.host, e => e.dataset.node !== undefined)[2].onclick()
  const { host } = run(view(), { tab: 'static', selected: picked })
  assert.equal(field(host, 'declared'), '宣言型: ext_pkg::thing')
  assert.match(field(host, 'phase'), /未判定/)
}

// runtime tab without a run / manifest: 未判定 with reason, no components
{
  const { host } = run(view(), { tab: 'runtime', selected: null })
  const note = q(host, e => e.dataset.runtimeStatus)[0]
  assert.match(note.textContent, /未判定: run_required/)
  assert.equal(q(host, e => e.dataset.node !== undefined).length, 0)
}

// runtime tab with a run: declared vs actual, unknown actual stays 未判定, unresolved connection shows candidates
{
  const rt = { status: 'ok', reason: null, runId: 'r1',
    components: [{ path: 'top.sb', declaredClass: 'p.sb', actualClass: 'x.fast', overridden: true },
                 { path: 'top.agt', declaredClass: 'p.agent', actualClass: 'unknown', overridden: false }],
    connections: [], checkpoints: [],
    details: {
      'top.sb': { declaredClass: 'p.sb', actualClass: 'x.fast', activeMode: 'unknown', phases: [], connectionState: 'unknown',
        connections: [], checkpoints: [{ checkpointId: 'CP-1' }], source: span },
      'top.agt': { declaredClass: 'p.agent', actualClass: 'unknown', activeMode: 'passive', phases: [{ name: 'build_phase' }],
        connectionState: 'unresolved', source: null, checkpoints: [],
        connections: [{ fromPort: 'agt.ap', toPort: 'unknown', status: 'unresolved', candidates: [{ fromPort: 'agt.ap', toPort: 'sb.imp' }] }] } } }
  const v = view({ runtime: rt })
  const sb = run(v, { tab: 'runtime', selected: { id: 'top.sb' } }).host
  assert.equal(field(sb, 'declared'), '宣言型: p.sb')
  assert.equal(field(sb, 'actual'), '実型: x.fast')
  assert.match(field(sb, 'mode'), /未判定/)
  assert.equal(field(sb, 'checkpoint'), '関連checkpoint: CP-1')
  const agt = run(v, { tab: 'runtime', selected: { id: 'top.agt' } })
  assert.match(field(agt.host, 'actual'), /未判定/)
  assert.ok(!field(agt.host, 'actual').includes('p.agent'))
  assert.match(q(agt.host, e => e.dataset.row === 'connection')[0].textContent, /未解決/)
  assert.equal(q(agt.host, e => e.dataset.row === 'connection-candidate').length, 1)
  const button = q(agt.host, e => e.dataset.jump === 'source')[0]
  assert.equal(button.disabled, true)
  button.onclick()
  assert.deepEqual(agt.jumps, [])
}

// runtime rejected (other run/snapshot/profile manifest): shown as 未判定 with reason
{
  const v = view({ runtime: { status: 'rejected', reason: 'manifest snapshotId does not match selection', components: [], connections: [], checkpoints: [] } })
  const { host } = run(v, { tab: 'runtime', selected: null })
  assert.match(q(host, e => e.dataset.runtimeStatus === 'rejected')[0].textContent, /未判定: manifest snapshotId/)
}

// a view of another snapshot or source disables the jump and is not accepted
{
  let picked
  const first = run(view(), { tab: 'static', selected: null }, { onSelect: s => { picked = s } })
  q(first.host, e => e.dataset.node !== undefined)[0].onclick()
  const other = run(view({ snapshotId: 's0' }), { tab: 'static', selected: picked })
  const b = q(other.host, e => e.dataset.jump === 'source')[0]
  assert.equal(b.disabled, true)
  b.onclick()
  assert.deepEqual(other.jumps, [])
  assert.equal(acceptUvmEnvironmentResponse(view({ snapshotId: 's0' }), 's1', 'ART').reason, 'version-mismatch')
  assert.equal(acceptUvmEnvironmentResponse(view({ sourceId: 'X' }), 's1', 'ART').reason, 'version-mismatch')
  assert.equal(acceptUvmEnvironmentResponse(null, 's1').reason, 'invalid')
  assert.equal(acceptUvmEnvironmentResponse({ state: 'running' }, 's1').reason, 'invalid')
  assert.equal(acceptUvmEnvironmentResponse(view(), 's1', 'ART').ok, true)
}

// no UVM class: reason shown as 未判定, empty tree
{
  const v = view({ status: 'unknown', reason: 'no UVM class in this source', static: { tree: [], classes: [], connections: [], constructions: [] } })
  const { host } = run(v, { tab: 'static', selected: null })
  assert.ok(q(host, e => e.tag === 'p' && e.textContent.startsWith('未判定')).length >= 1)
  assert.equal(q(host, e => e.dataset.node !== undefined).length, 0)
}

// tab/run callbacks
{
  const calls = []
  const { host } = run(view(), { tab: 'runtime', selected: null, run: 'r9' }, { onTab: t => calls.push(t), onRun: r => calls.push('run:' + r) })
  q(host, e => e.dataset.tab === 'static')[0].onclick()
  const input = q(host, e => e.dataset.field === 'run')[0]
  assert.equal(input.value, 'r9')
  input.onchange()
  assert.deepEqual(calls, ['static', 'run:r9'])
}
console.log('ok')
