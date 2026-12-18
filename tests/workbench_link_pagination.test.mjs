import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

// Run the production event branch with a controllable transport. The stub
// deliberately does not honor abort, as an already delivered reply can race.
const source = readFileSync(new URL('../viewer/app.js', import.meta.url), 'utf8')
function between(start, end) {
  const from = source.indexOf(start)
  const to = source.indexOf(end, from + start.length)
  assert.ok(from >= 0 && to > from, 'Find the production handler')
  return source.slice(from, to)
}
const cancel = between('function cancelNavigation(){', 'function failedWindow(){')
const handler = between("  const linkPage=e.target.closest('[data-link-page]')", "  const hit=e.target.closest('[data-hit]')")

function setup() {
  const links = {dataset:{owner:'A'}, innerHTML:'A:0'}
  const notice = {textContent:''}
  const queued = []
  const rows = new Map(['A','B'].map(id => [id, {remoteId:id, targetCount:101, targets:[], offset:0}]))
  const vm = runInNewContext(`
    let navigation=0, linkRequest=null, linkOffset=0, pendingWindow=null, restoring=false, restoreView=null
    const selectionLookup={cancel(){}}, browse='/api/browse/'
    const $=id=>id==='links'?links:id==='notice'?notice:{}
    const db=new Map([['A',{id:'A'}], ['B',{id:'B'}]])
    const implementation=owner=>rows.get(owner.id)
    const linkBar=(owner,result,offset)=>owner.id+':'+offset+':'+result.targets.join(',')
    ${cancel}
    ({
      click: async e=>{${handler}},
      select(owner){cancelNavigation(); links.dataset.owner=owner; links.innerHTML=owner+':0'; linkOffset=0}
    })
  `, { links, notice, rows, AbortController, fetch: (url, {signal}) =>
    new Promise(resolve => queued.push({url, signal, resolve})) })
  const click = () => vm.click({ target:{ closest: () => ({dataset:{linkPage:'1'}}) } })
  const release = (index, ok, label) => queued[index].resolve({
    ok, json: async () => ({targets:[label]}),
  })
  return { links, notice, queued, rows, click, select:vm.select, release }
}

test('late 503 from A does not put an error on B', async () => {
  const s = setup()
  const request = s.click()
  assert.match(s.queued[0].url, /impact\/A\?start=100$/)
  s.select('B')
  s.release(0, false)
  await request
  assert.equal(s.notice.textContent, '')
  assert.equal(s.links.innerHTML, 'B:0')
  assert.equal(s.queued[0].signal.aborted, true)
})

for (const ok of [true, false]) test(`obsolete A ${ok ? '200' : '503'} cannot overwrite new A after A→B→A`, async () => {
  const s = setup()
  const oldest = s.click()
  s.select('B')
  s.select('A')
  const latest = s.click()
  s.release(1, true, 'new')
  await latest
  s.release(0, ok, 'old')
  await oldest
  assert.equal(s.links.innerHTML, 'A:100:new')
  assert.equal(s.notice.textContent, '')
})

test('old A 200 is ignored even without a replacement page request', async () => {
  const s = setup()
  const oldest = s.click()
  s.select('B')
  s.select('A')
  s.release(0, true, 'old')
  await oldest
  assert.equal(s.links.innerHTML, 'A:0')
  assert.equal(s.rows.get('A').offset, 0)
})

test('latest 503 remains visible and does not replace the list', async () => {
  const s = setup()
  const request = s.click()
  s.release(0, false)
  await request
  assert.equal(s.notice.textContent, 'リンクを取得できません。')
  assert.equal(s.links.innerHTML, 'A:0')
})
