import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

// Run the production event branch with a controllable transport. The stub
// deliberately does not honor abort, as an already delivered reply can race.
const source = readFileSync(new URL('../viewer/app/app.js', import.meta.url), 'utf8').replace(/\r\n/g,'\n')
function between(start, end) {
  const from = source.indexOf(start)
  const to = source.indexOf(end, from + start.length)
  assert.ok(from >= 0 && to > from, 'Find the production handler')
  return source.slice(from, to)
}
const cancel = between('function cancelNavigation(', 'function failedWindow(){')
const cancelEvidence = between('function cancelEvidencePatternPage(){', 'let swapped=false')
const handler = between("  const linkPage=e.target.closest('[data-link-page]')", "  const hit=e.target.closest('[data-hit]')")

function setup() {
  const links = {dataset:{owner:'A'}, innerHTML:'A:0'}
  const notice = {textContent:''}
  const queued = []
  const rows = new Map(['A','B'].map(id => [id, {remoteId:id, targetCount:101, targets:[], offset:0}]))
  const vm = runInNewContext(`
    let navigation=0, linkRequest=null, linkOffset=0, pendingWindow=null, restoring=false, restoreView=null
    let hitRequest=0, hitController=null
    const historySourcePositions=new Map()
    let relatedNavigation=null, restoringReloadPositions=false
    const selectionLookup={cancel(){}}, sourcePrefetch={cancel(){}}, browse='/api/browse/'
    const quickIntents={cancel(){}}
    const $=id=>id==='links'?links:id==='notice'?notice:{}
    const db=new Map([['A',{id:'A'}], ['B',{id:'B'}]])
    const implementation=owner=>rows.get(owner.id)
    const linkBar=(owner,result,offset)=>owner.id+':'+offset+':'+result.targets.join(',')
    let evidencePatternRequest=null
    ${cancelEvidence}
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

// The evidence-specific paginator queries the same pattern catalog but owns its
// own view lifetime. Simulate a server reply that wins the transport abort race.
const evidenceHandler = between("for(const [label,start] of [['前のパタン'", "      };nav.append(button)")
  .split('button.onclick=')[1] + '}'

function evidenceSetup(){
  const queued=[], notice={textContent:''}, rendered=[]
  const vm=runInNewContext(`
    let current={id:'A'}, rightKind='evidence', navigation=0, evidencePatternRequest=null
    let selectedPattern='VP-01',selectedCheckpoint='CP-01',preserveSpecScroll=false
    const owner={id:'A'}, start=20, $=()=>notice
    const render=()=>rendered.push([current.id,selectedPattern,selectedCheckpoint])
    const fetchPatternPage=(id,query,signal)=>new Promise((resolve,reject)=>queued.push({id,query,signal,resolve,reject}));
    ${cancelEvidence}
    ({click:${evidenceHandler}, move(id,kind){navigation++;current={id};rightKind=kind}})
  `,{queued,notice,rendered,AbortController})
  return {...vm,queued,notice,rendered}
}

test('obsolete evidence error is hidden after requirement navigation',async()=>{
  const s=evidenceSetup(), pending=s.click()
  s.move('B','evidence')
  s.queued[0].reject(Error('遅延エラー'))
  await pending
  assert.equal(s.notice.textContent,'')
})

test('obsolete evidence page cannot reset selection after leaving and returning',async()=>{
  const s=evidenceSetup(), pending=s.click()
  s.move('A','rtl')
  s.move('A','evidence')
  s.queued[0].resolve(true)
  await pending
  assert.deepEqual(s.rendered,[])
})

test('new evidence page cancels earlier page; errors of active request are shown',async()=>{
  const s=evidenceSetup(), first=s.click(), second=s.click()
  assert.equal(s.queued[0].signal.aborted,true)
  s.queued[1].reject(Error('現在のエラー'))
  await second
  s.queued[0].reject(Error('遅延エラー'))
  await first
  assert.equal(s.notice.textContent,'現在のエラー')
})

test('active evidence page still resets pattern and checkpoint for rendering',async()=>{
  const s=evidenceSetup(), pending=s.click()
  s.queued[0].resolve(true)
  await pending
  assert.equal(JSON.stringify(s.rendered),'[["A",null,null]]')
})

// C08 (#134, AT-007 / UIA-09): 100 related-link page requests answered in reverse order.
// Only the last request may change the list or the notice, whatever the others return.
for (const mode of ['all-200', 'mixed-200-503']) test(`100 link page requests answered in reverse: only the last applies (${mode})`, async () => {
  const s = setup()
  const pending = []
  for (let i = 0; i < 100; i++) {
    s.select(i % 2 ? 'B' : 'A')
    pending.push(s.click())
  }
  assert.equal(s.queued.length, 100)
  assert.equal(s.queued.slice(0, 99).every(q => q.signal.aborted), true)
  assert.equal(s.queued[99].signal.aborted, false)
  for (let i = 99; i >= 0; i--) s.release(i, mode === 'all-200' ? true : i === 99 || i % 2 === 0 ? true : false, 'r' + i)
  await Promise.all(pending)
  assert.equal(s.links.innerHTML, 'B:100:r99')
  assert.equal(s.notice.textContent, '')
})

test('100 requests where the last one fails: the error is shown once and the list is kept', async () => {
  const s = setup()
  const pending = []
  for (let i = 0; i < 100; i++) { s.select(i % 2 ? 'B' : 'A'); pending.push(s.click()) }
  for (let i = 99; i >= 0; i--) s.release(i, i !== 99, 'r' + i)
  await Promise.all(pending)
  assert.equal(s.links.innerHTML, 'B:0')
  assert.notEqual(s.notice.textContent, '')
})
