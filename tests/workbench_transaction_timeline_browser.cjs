/** docs/74 6.2 transaction timeline in the real Workbench: button -> /api/transaction-timeline (windowed) -> lanes, selection, navigation.
 * The timeline API is answered by an isolated fixture (page.route) so no shared data is touched:
 *   node tests/workbench_transaction_timeline_browser.cjs
 * Judged by DOM data attributes, selected ID and the dialog operation log; images are not evidence.
 * On success it writes evidence/browser/transaction-timeline-probe.json. */
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const {spawn} = require('node:child_process')
const {createInterface} = require('node:readline')
const {resolve} = require('node:path')
const fs = require('node:fs')

const ev = (id, kind, t, o = {}) => ({id, transactionRef: 'T1', instanceRef: 'u0', channelRef: 'wr', domainRef: 'clk', eventKind: kind,
  origin: 'observed', localEdge: t, absoluteTime: {tick: t, unit: 'ps', base: 'run1'}, ...o})
const EVENTS = [
  ev('a1', 'accept', 10, {links: {rtl: 'RTL-1'}}), ev('a2', 'complete', 60), ev('x1', 'accept', 10, {origin: 'expected'}),
  ev('b1', 'accept', 20, {transactionRef: 'T2'}), ev('b2', 'reset', 30, {transactionRef: 'T2'}),
  ev('c1', 'accept', 5000, {transactionRef: 'T3'}), ev('c2', 'complete', 5100, {transactionRef: 'T3'}),
  ev('e1', 'accept', 15, {transactionRef: 'T4', origin: 'expected'})]
const GAPS = [{id: 'g1', start: 30, end: 45}]
const pos = e => e.absoluteTime.tick

function answer(url) {
  const m = url.pathname.match(/transaction-timeline\/([a-f0-9]{64})$/)
  const axis = url.searchParams.get('axis'), from = +url.searchParams.get('from'), to = +url.searchParams.get('to')
  const lanes = new Map()
  for (const e of EVENTS) {
    const k = [e.transactionRef, e.origin].join('/')
    lanes.set(k, (lanes.get(k) || []).concat(e))
  }
  const events = [...lanes.values()].filter(g => Math.max(...g.map(pos)) >= from && Math.min(...g.map(pos)) <= to).flat()
  return {snapshotId: m[1], profileId: 'P', status: 'ok', reason: null, axis, range: [from, to], extent: [10, 5100], events,
    gaps: GAPS.filter(g => g.end >= from && g.start <= to), coverage: [{id: 'c', start: 0, end: 100}], unplaced: [], excluded: [], verdicts: {}}
}

async function run() {
  let browser, server
  try {
    let url = process.env.AEL_WORKBENCH_URL
    if (!url) {
      server = spawn(process.env.AEL_PYTHON || 'python', ['-u', '-c', 'from serve import run; run(port=0)'], {cwd: resolve(__dirname, '..')})
      const lines = createInterface({input: server.stdout})
      url = await new Promise((ok, fail) => {
        const timer = setTimeout(() => fail(Error('Server startup timed out')), 30000)
        server.once('error', fail)
        lines.on('line', l => { const m = l.match(/http:\/\/127\.0\.0\.1:\d+\//); if (m) { clearTimeout(timer); ok(m[0]) } })
      })
    }
    browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined, args: ['--no-sandbox']})
    const page = await browser.newPage({viewport: {width: 1280, height: 720}})
    page.setDefaultTimeout(15000)
    const errors = [], requests = []
    let overrideProfile=null, timelineProfile=null
    page.on('pageerror', e => errors.push(e.message))
    await page.route('**/api/transaction-timeline/**', async route => {
      const u = new URL(route.request().url())
      requests.push([u.searchParams.get('axis'), +u.searchParams.get('from'), +u.searchParams.get('to')])
      const actual=await (await route.fetch()).json()
      timelineProfile=actual.profileId
      route.fulfill({contentType: 'application/json', body: JSON.stringify({...answer(u),profileId:overrideProfile||actual.profileId})})
    })
    await page.route('**/api/transaction-timeline-search/**',async route=>{
      const u=new URL(route.request().url()), q=u.searchParams.get('q'), axis=u.searchParams.get('axis')
      const hits=EVENTS.filter(e=>e.id===q||e.transactionRef===q).sort((a,b)=>pos(a)-pos(b))
      const offset=+u.searchParams.get('offset')
      const items=hits.slice(offset,offset+100).map(e=>({id:e.id,transactionRef:e.transactionRef,origin:e.origin,
        position:axis==='cycle'?e.localEdge:pos(e)}))
      await route.fulfill({contentType:'application/json',body:JSON.stringify({snapshotId:u.pathname.split('/').at(-1),
        profileId:overrideProfile||timelineProfile,axis,status:'ok',items,total:hits.length,offset})})
    })
    await page.goto(url)
    await page.locator('summary').getByText('ファイル', {exact:true}).click()
    await page.getByRole('button', {name: 'Transactionタイムライン', exact: true}).click()
    const root = page.locator('#transaction-timeline')
    await root.locator('[data-lane-origin]').first().waitFor()
    const log = async () => JSON.parse(await root.getAttribute('data-tt-log'))

    // lanes: instance -> channel -> transaction, origins separated, only the visible window fetched
    assert.equal(await root.locator('[data-lane-kind="instance"]').count(), 1)
    assert.deepEqual((await root.locator('[data-lane-origin]').evaluateAll(es => es.map(e => e.dataset.laneOrigin))).sort(),
      ['expected', 'expected', 'observed', 'observed'])
    assert.equal(await root.locator('[data-event-id="c1"]').count(), 0, 'event outside the visible window must not be drawn')
    assert.ok(requests.every(([, from, to]) => to - from < 2048), 'requests must be windows, not the whole series')

    // unknown verdict is shown as 未判定, never as a confirmed result
    assert.ok((await root.locator('[data-lane-origin]').evaluateAll(es => es.every(e => e.dataset.verdict === 'unknown' && /未判定/.test(e.textContent)))))

    // reset interruption and unobserved are separate
    assert.equal(await root.locator('[data-lane-origin="observed"][data-status="reset_interrupted"]').count(), 1)
    assert.match(await root.locator('[data-tt-unobserved]').getAttribute('data-unobserved'), /T4/)

    // dump gap is a separate mark and splits the in-flight span
    assert.equal(await root.locator('[data-gap="g1"]').count(), 1)

    // selection and navigation only from recorded refs
    await root.locator('[data-event-id="a1"][data-item="marker"]').click()
    assert.equal(await root.getAttribute('data-tt-selected'), 'a1')
    assert.equal(await root.locator('[data-nav="rtl"]').isDisabled(), false)
    assert.equal(await root.locator('[data-nav="wave"]').isDisabled(), true)

    // ID search selects without inventing a hit
    await root.locator('[data-tt-search]').fill('b1')
    await root.locator('[data-tt-search-go]').click()
    await root.locator('[data-tt-search-id="b1"]').waitFor()
    await page.locator('#transaction-timeline[data-tt-selected="b1"]').waitFor()
    assert.equal(await root.getAttribute('data-tt-selected'), 'b1')

    // filter and collapse
    await root.locator('[data-tt-filter]').fill('T2')
    assert.equal(await root.locator('[data-lane-origin]').count(), 1)
    await root.locator('[data-tt-filter]').fill('')
    await root.locator('[data-collapse="u0"]').click()
    assert.equal(await root.locator('[data-lane-origin]').count(), 0)
    await root.locator('[data-collapse="u0"]').click()
    assert.equal(await root.locator('[data-lane-origin]').count(), 4)

    // cursor and range selection on the ruler
    const ruler = root.locator('[data-tt-ruler]')
    await ruler.click({position: {x: 20, y: 5}})
    assert.notEqual(await root.getAttribute('data-tt-cursor'), '')
    await ruler.click({position: {x: 120, y: 5}, modifiers: ['Shift']})
    assert.match(await root.getAttribute('data-tt-selection'), /^\d+,\d+$/)

    // zoom and pan change the window and fetch only what is missing
    const before = await root.getAttribute('data-tt-view')
    await root.locator('[data-tt-pan-right]').click()
    assert.notEqual(await root.getAttribute('data-tt-view'), before)
    await root.locator('[data-tt-zoom-in]').click()
    assert.ok((await log()).some(e => e.view))

    // A response for another profile must not enter the current cache.
    overrideProfile='other-profile'
    await root.locator('[data-tt-reload]').click()
    await page.waitForFunction(()=>document.querySelector('[data-tt-status]').textContent.includes('版または軸が一致しない'))
    overrideProfile=null
    await root.locator('[data-tt-reload]').click()
    await root.locator('[data-event-id="a1"][data-item="marker"]').waitFor()

    // Source navigation closes the dialog. Reopening preserves the selection.
    await root.locator('[data-event-id="a1"][data-item="marker"]').click()
    await root.locator('[data-nav="rtl"]').click()
    assert.equal(await root.isVisible(),false)
    await page.locator('summary').getByText('ファイル',{exact:true}).click()
    await page.getByRole('button',{name:'Transactionタイムライン',exact:true}).click()
    assert.equal(await root.getAttribute('data-tt-selected'),'a1')
    assert.ok((await log()).some(e=>e.navigate==='rtl'&&e.event==='a1'))

    // Exercise the specified viewport sizes and both themes at the requested zoom levels.
    for(const [width,height,zoom] of [[1280,720,1],[1920,1080,1.25],[2560,1440,1.5]]){
      await page.setViewportSize({width,height})
      for(const theme of ['light','dark']){
        await page.evaluate(({theme,zoom})=>{document.documentElement.dataset.theme=theme;document.body.style.zoom=zoom},
          {theme,zoom})
        await root.locator('[data-event-id="a1"][data-item="marker"]').click()
        assert.equal(await root.getAttribute('data-tt-selected'),'a1')
      }
    }

    assert.deepEqual(errors, [])
    fs.writeFileSync(resolve(__dirname, '../evidence/browser/transaction-timeline-probe.json'),
      JSON.stringify({passed: true, requests, log: await log()}, null, 1))
    console.log('transaction timeline browser ok')
  } finally {
    if (browser) await browser.close()
    if (server) server.kill()
  }
}
run().catch(e => { console.error(e); process.exit(1) })
