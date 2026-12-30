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

function setup(handlerSource = handler) {
  const links = {dataset:{owner:'A'}, innerHTML:'A:0',querySelectorAll:()=>[]}
  const notice = {textContent:''}
  const queued = []
  const rows = new Map(['A','B'].map(id => [id, {remoteId:id, targetCount:101, targets:[], offset:0}]))
  const vm = runInNewContext(`
    let navigation=0, patternPageRequest=null, linkRequest=null, linkOffset=0, pendingWindow=null, restoring=false, restoreView=null
    let hitRequest=0, hitController=null
    const historySourcePositions=new Map()
    let relatedNavigation=null, restoringReloadPositions=false, restoreAccessController=null, relationMapSelection=null
    const selectionLookup={cancel(){}}, sourcePrefetch={cancel(){}}, browse='/api/browse/'
    const quickIntents={cancel(){}}
    const $=id=>id==='links'?links:id==='notice'?notice:{}
    const db=new Map([['A',{id:'A'}], ['B',{id:'B'}]])
    const implementation=owner=>rows.get(owner.id)
    const linkBar=(owner,result,offset)=>owner.id+':'+offset+':'+result.targets.join(',')
    let relatedPageRequest=null
    const relatedSteps={reset(){}},rightKind='rtl',artifactTabs={},rtlPrimaryAnchor=null
    ${between('let mountedLinks=null','function linkBar(')}
    let evidencePatternRequest=null
    ${cancelEvidence}
    ${cancel}
    ({
      click: async e=>{${handlerSource}},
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

test('a delayed JSON body cannot overwrite a reselected owner', async () => {
  const s = setup()
  const oldest = s.click()
  let finishBody
  s.queued[0].resolve({ok:true,json:()=>new Promise(resolve=>{finishBody=resolve})})
  await new Promise(resolve=>setImmediate(resolve))
  assert.equal(typeof finishBody,'function')
  s.select('B')
  s.select('A')
  finishBody({targets:['obsolete']})
  await oldest
  assert.equal(s.links.innerHTML,'A:0')
  assert.equal(s.notice.textContent,'')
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
async function reverseLinkPages(s, mode) {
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
  assert.deepEqual(s.rows.get('A').targets, [])
  assert.equal(s.rows.get('A').offset, 0)
}

for (const mode of ['all-200', 'mixed-200-503']) test(`100 link page requests answered in reverse: only the last applies (${mode})`, () => reverseLinkPages(setup(), mode))

// Fault controls: with cancellation or the freshness check removed from the
// link branch, the reverse-order scenario above must fail.
async function passes(run) {
  try { await run(); return true } catch (error) { if (error instanceof assert.AssertionError) return false; throw error }
}

function mutateLinkHandler(from, to) {
  const mutated = handler.replace(from, to)
  assert.notEqual(mutated, handler, 'The fault control must change the handler')
  return mutated
}

// Without select() in between, only the handler's own abort can cancel the earlier request.
async function repeatedClickReplacesEarlier(s) {
  const first = s.click(), second = s.click()
  assert.equal(s.queued[0].signal.aborted, true)
  s.release(1, true, 'new')
  await second
  s.release(0, true, 'old')
  await first
  assert.equal(s.links.innerHTML, 'A:100:new')
}

test('repeated link clicks: the earlier request is aborted and its late 200 is ignored', () => repeatedClickReplacesEarlier(setup()))

test('fault control: removing the link request abort fails the repeated-click scenario', async () => {
  const mutated = mutateLinkHandler('      linkRequest?.abort()\n      const controller=new AbortController(), intent=navigation',
    '      const controller=new AbortController(), intent=navigation')
  assert.equal(await passes(() => repeatedClickReplacesEarlier(setup(mutated))), false)
})

test('fault control: removing the link freshness check fails the reverse-order scenario', async () => {
  const mutated = mutateLinkHandler('const isCurrent=()=>!controller.signal.aborted&&', 'const isCurrent=()=>true||')
  assert.equal(await passes(() => reverseLinkPages(setup(mutated), 'all-200')), false)
  assert.equal(await passes(() => reverseLinkPages(setup(mutated), 'mixed-200-503')), false)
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

// C08 (#134): verification pattern pages answered in reverse order.
const patternPageFetch = between('let patternPageRequest=null', 'function cancelNavigation(')
const patternPageClick = between("  const patternPageStep=e.target.closest('[data-pattern-page]')?.dataset.patternPage", "  const checkpoint=e.target.closest('[data-checkpoint]')")

function patternPageSetup(clickSource = patternPageClick, fetchSource = patternPageFetch) {
  const queued = [], notice = {textContent:''}, rendered = []
  const vm = runInNewContext(`
    let linkRequest=null, navigation=0, current={id:'A'}, leftPattern=false
    let selectedPattern='X', selectedCheckpoint='C', patternKey='k', preserveSpecScroll=false
    const remotePatterns=new Map([['A',{ids:[],total:200,offset:0}]]), patternPageSize=20
    const patternCache=new Map(), patternCacheWeight=0, browse='/api/browse/'
    const patterns=()=>[], hydrateWindow=()=>{}
    const rememberPatternPage=(id,page)=>remotePatterns.set(id,page)
    const $=id=>id==='notice'?notice:{scrollTop:0}
    const render=()=>rendered.push(selectedPattern)
    ${fetchSource}
    ({click:async e=>{${clickSource}}})
  `, {queued, notice, rendered, AbortController, URLSearchParams,
    fetch: (url, {signal}) => new Promise((resolve, reject) => queued.push({url, signal, resolve, reject}))})
  const release = (index, ok) => {
    const q = queued[index]
    if (!ok) return q.resolve({ok:false})
    const start = Number(new URL(q.url, 'http://x').searchParams.get('start'))
    q.resolve({ok:true, json: async () => ({ids:['r'+index], total:200, offset:start})})
  }
  const click = () => vm.click({target:{closest:() => ({dataset:{patternPage:'1'}})}})
  return {queued, notice, rendered, click, release}
}

async function patternPageLastApplies(s) {
  const pending = []
  for (let i = 0; i < 100; i++) pending.push(s.click())
  assert.equal(s.queued.slice(0, 99).every(q => q.signal.aborted), true)
  for (let i = 99; i >= 0; i--) s.release(i, i === 99 || i % 2 === 0)
  await Promise.all(pending)
  assert.equal(s.notice.textContent, '')
  assert.equal(s.rendered.length, 1)
}

async function patternPageLast503Keeps(s) {
  const pending = []
  for (let i = 0; i < 100; i++) pending.push(s.click())
  for (let i = 99; i >= 0; i--) s.release(i, i !== 99)
  await Promise.all(pending)
  assert.equal(s.notice.textContent, '検証パタンを取得できません。')
  assert.equal(s.rendered.length, 0)
}

test('pattern page: last request alone applies; older 200 and 503 responses are ignored', () => patternPageLastApplies(patternPageSetup()))

test('pattern page: last 503 shows the error and keeps the earlier page', () => patternPageLast503Keeps(patternPageSetup()))

// C08 (#134): related-range steps answered in reverse order.
const relatedNavigationSource = between('async function navigateRelated(step,fromStart=false){', 'async function navigateVerification(step){')

function relatedSetup(source = relatedNavigationSource) {
  const queued = [], notice = {textContent:''}, links = {innerHTML:'',contains:()=>false}, rendered = []
  const vm = runInNewContext(`
    let relatedNavigation=null, pinned=null, current={id:'A'}, rightKind='rtl', candidatePreview=false
    let lastJump=null, candidateFocus=null, linkOffset=0, preserveSpecScroll=false
    const browse='/api/browse/', db=new Map()
    const rows=new Map([['A',{remoteId:'IA',targetCount:2,targets:[],offset:0}]])
    const implementation=owner=>rows.get(owner.id)
    const $=id=>id==='links'?links:notice
    const linkBar=(owner,impact,offset)=>owner.id+':'+offset
    const setMobilePane=()=>{}, render=anchor=>rendered.push(anchor?.id??null)
    ${source}
    ({navigate:(step,fromStart)=>navigateRelated(step,fromStart)})
  `, {queued, notice, links, rendered, document:{activeElement:null}, AbortController, URLSearchParams,
    fetch: (url, {signal}) => new Promise((resolve, reject) => queued.push({url, signal, resolve, reject}))})
  return {...vm, queued, notice, links, rendered}
}

const relatedReply = (ok, anchorId) => ({ok, status: ok ? 200 : 503,
  json: async () => ({anchor:{id:anchorId, valid:true, artifact:'RTL'}, offset:0})})

test('related step: a single 200 renders its range', async () => {
  const s = relatedSetup(), pending = s.navigate(1)
  s.queued[0].resolve(relatedReply(true, 'ONLY'))
  assert.equal(await pending, true)
  assert.deepEqual(s.rendered, ['ONLY'])
})

for (const ok of [true, false]) test(`related step: obsolete ${ok ? '200' : '503'} after a newer step is ignored`, async () => {
  const s = relatedSetup(), old = s.navigate(1), latest = s.navigate(1)
  assert.equal(s.queued[0].signal.aborted, true)
  s.queued[1].resolve(relatedReply(true, 'NEW'))
  assert.equal(await latest, true)
  s.queued[0].resolve(relatedReply(ok, 'OLD'))
  assert.equal(await old, undefined)
  assert.deepEqual(s.rendered, ['NEW'])
  assert.equal(s.notice.textContent, '')
})

test('related step: obsolete network error after a newer step is silent', async () => {
  const s = relatedSetup(), old = s.navigate(1), latest = s.navigate(1)
  s.queued[1].resolve(relatedReply(true, 'NEW'))
  await latest
  s.queued[0].reject(Error('遅延エラー'))
  assert.equal(await old, undefined)
  assert.equal(s.notice.textContent, '')
})

test('related step: latest 503 is reported to the caller', async () => {
  const s = relatedSetup(), latest = s.navigate(1)
  s.queued[0].resolve(relatedReply(false, 'X'))
  await assert.rejects(latest, {message: '関連範囲を取得できません。'})
  assert.deepEqual(s.rendered, [])
})

function mutate(text, from, to) {
  const mutated = text.split(from).join(to)
  assert.notEqual(mutated, text, 'The fault control must change the source')
  return mutated
}

async function breaksUnder(run) {
  try { await run() } catch { return true }
  return false
}

async function obsoleteRelatedReplies(source) {
  const s = relatedSetup(source), old = s.navigate(1), latest = s.navigate(1)
  s.queued[1].resolve(relatedReply(true, 'NEW'))
  assert.equal(await latest, true)
  s.queued[0].resolve(relatedReply(true, 'OLD'))
  assert.equal(await old, undefined)
  assert.deepEqual(s.rendered, ['NEW'])
}

async function obsoleteRelatedErrors(source) {
  const s = relatedSetup(source), old = s.navigate(1), latest = s.navigate(1)
  s.queued[1].resolve(relatedReply(true, 'NEW'))
  await latest
  s.queued[0].resolve(relatedReply(false, 'OLD'))
  assert.equal(await old, undefined)
  assert.equal(s.notice.textContent, '')
}

test('fault control: removing the related-range cancellation fails the obsolete 200 scenario', async () => {
  const mutated = mutate(relatedNavigationSource, 'relatedNavigation?.abort()\n', '')
  assert.equal(await breaksUnder(() => obsoleteRelatedReplies(mutated)), true)
})

test('fault control: removing the related-range freshness checks fails the obsolete 200 and 503 scenarios', async () => {
  const mutated = mutate(relatedNavigationSource, 'controller.signal.aborted||', 'false||')
  assert.equal(await breaksUnder(() => obsoleteRelatedReplies(mutated)), true)
  assert.equal(await breaksUnder(() => obsoleteRelatedErrors(mutated)), true)
})

test('fault control: removing the pattern page cancellation and freshness check fails both pattern scenarios', async () => {
  const click = mutate(mutate(patternPageClick, 'linkRequest?.abort()\n', ''),
    '!controller.signal.aborted&&linkRequest===controller&&', 'true&&')
  const fetch = mutate(mutate(patternPageFetch, 'patternPageRequest?.abort()', ''),
    'const active=()=>patternPageRequest===controller&&!controller.signal.aborted&&\n    current.id===id&&navigation===intent',
    'const active=()=>true')
  assert.equal(await breaksUnder(() => patternPageLastApplies(patternPageSetup(click, fetch))), true)
  assert.equal(await breaksUnder(() => patternPageLast503Keeps(patternPageSetup(click, fetch))), true)
})
