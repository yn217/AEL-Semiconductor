/** REM-003 / C02: inventory every command surface (menus, work tabs toolbar, pane commands) at each theme and width.
 *  Run against an already-started SAEL sync_fifo server (same setup as workbench_command_groups_browser.cjs).
 *  Pass --static to check only viewer/app/index.html without a browser. */
const assert = require('node:assert/strict')
const { readFileSync, mkdirSync, writeFileSync } = require('node:fs')
const { join } = require('node:path')

const SURFACES = [
  ['global-menu', '.global-commands button'],
  ['work-commands', '#work-commands button'],
  ['work-guide', '#work-guide button'],
  ['pane-commands', '.pane-commands button'],
  ['work-tabs', '#work-mode button'],
  ['engineering-categories', '#engineering-categories button'],
  ['pane-switch', '#pane-switch button'],
  ['pane-header', 'main h2 > button'],
  ['pane-body', 'main section > button'],
]
const CONTRACT = JSON.parse(readFileSync(join(__dirname, 'contracts', 'workbench-command-inventory.json'), 'utf8'))
const LISTED = new Map([...Object.entries(CONTRACT.static), ...CONTRACT.dynamic.map(d => [d.key, d])])

function staticCheck() {
  const html = readFileSync(join(__dirname, '..', 'viewer', 'app/index.html'), 'utf8')
  const ids = [...html.matchAll(/<button\b[^>]*\sid="([^"]+)"/g)].map(m => m[1])
  const dup = ids.filter((id, i) => ids.indexOf(id) !== i)
  assert.deepEqual(dup, [], `duplicate button ids: ${dup}`)
  for (const id of ['theme', 'follow', 'link-lines', 'review-open', 'relation-map'])
    assert.equal(ids.filter(x => x === id).length, 1, `${id} must appear exactly once`)
  const menus = [...html.matchAll(/<details\b[^>]*data-command-menu[^>]*>\s*<summary>([^<]+)<\/summary>/g)].map(m => m[1])
  const dupMenus = menus.filter((m, i) => menus.indexOf(m) !== i)
  assert.deepEqual(dupMenus, [], `duplicate menu labels: ${dupMenus}`)
  console.log(`PASS static: ${ids.length} button ids unique, ${menus.length} menus unique`)
}

async function run() {
  if (process.argv.includes('--static')) return staticCheck()
  staticCheck()
  const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
    args: process.env.CHROMIUM_EXECUTABLE ? ['--no-sandbox', '--disable-gpu'] : [],
  })
  const out = process.env.AEL_INVENTORY_OUT
  const report = []
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, locale: 'ja-JP' })
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    await page.goto(process.env.AEL_WORKBENCH_URL || 'http://127.0.0.1:8765/')
    await page.locator('#jump option[value="REQ-FIFO-001"]').waitFor({ state: 'attached', timeout: 45000 })
    await page.locator('#jump').selectOption('REQ-FIFO-001')

    const collect = () => page.evaluate(surfaces => {
      const rows = []
      for (const [surface, selector] of surfaces) {
        for (const el of document.querySelectorAll(selector)) {
          // Dialogs and contextual result rows are outside the command surfaces.
          if (el.closest('dialog, [role="dialog"], [data-command-contextual], .source-location-jump')) continue
          const menu = el.closest('details')
          const pane = el.closest('[data-mp-pane]')?.dataset.mpPane
          const key = el.id || [...el.attributes].filter(a => a.name.startsWith('data-'))
            .map(a => a.value ? `${a.name}=${a.value}` : a.name)[0]
            || 'text:' + el.textContent.trim().replace(/\s+/g, ' ')
          rows.push({
            surface,
            key, pane,
            label: (el.getAttribute('aria-label') || el.textContent).trim().replace(/\s+/g, ' '),
            menu: menu?.querySelector(':scope > summary')?.textContent.trim() || null,
            disabled: el.disabled || el.hasAttribute('hidden') || false,
            hidden: el.hasAttribute('hidden'),
          })
        }
      }
      return rows
    }, SURFACES).then(rows => rows.filter(row => LISTED.has(row.key) ||
      (row.menu !== '保存した履歴' && !CONTRACT.runtimeExcluded.some(excluded => excluded.label === row.label &&
        excluded.reason.includes('scopeExcluded')))))

    // Each command element must be a single DOM control, and none may be duplicated across surfaces.
    const check = (rows, tag) => {
      const seen = new Map()
      for (const r of rows) {
        const id = `${r.surface}:${r.key}`
        const instance = `${r.key}@${r.pane || ''}`
        assert.ok(!seen.has(instance), `${tag}: duplicated command ${r.key} (${seen.get(instance)} and ${r.surface})`)
        seen.set(instance, r.surface)
        assert.ok(r.label.length > 0, `${tag}: command without label ${id}`)
        const listed = LISTED.get(r.key)
        assert.ok(listed, `${tag}: command ${id} is offered but not in the inventory (unlisted operation)`)
        assert.equal(listed.surface, r.surface, `${tag}: ${r.key} surface`)
        const where = r.menu ? 'menu:' + r.menu : null
        if (where) assert.equal(listed.destination, where, `${tag}: ${r.key} destination`)
        else assert.ok(!listed.destination.startsWith('menu:'), `${tag}: ${r.key} is in no menu but inventory says ${listed.destination}`)
      }
    }
    // A command must be reachable: visible, or inside a menu that opens to show it.
    const reachable = async (tag) => {
      const missing = await page.evaluate(async surfaces => {
        const bad = []
        for (const [, selector] of surfaces) {
          for (const el of document.querySelectorAll(selector)) {
            if (el.closest('[hidden], dialog, [role="dialog"], [data-command-contextual], .source-location-jump')) continue
            // Responsive alternatives are intentionally absent at other widths.
            if (el.closest('#pane-switch') && !el.getClientRects().length) continue
            if (el.id === 'aux-toggle' && getComputedStyle(el).display === 'none') continue
            if (el.hasAttribute('data-max-pane') && getComputedStyle(el).display === 'none') continue
            const closed = [...document.querySelectorAll('details:not([open])')].filter(d => d.contains(el))
            closed.forEach(d => { d.open = true })
            const shown = el.getClientRects().length > 0
            closed.forEach(d => { d.open = false })
            if (!shown) bad.push(el.id || el.textContent.trim())
          }
        }
        return bad
      }, SURFACES)
      assert.deepEqual(missing, [], `${tag}: unreachable commands ${missing}`)
    }

    for (const theme of ['dark', 'light']) {
      const isLight = await page.evaluate(() => document.body.classList.contains('light'))
      if ((theme === 'light') !== isLight) {
        await page.locator('.global-commands summary').filter({ hasText: /^表示$/ }).click()
        await page.locator('#theme').click()
        await page.waitForFunction(light => document.body.classList.contains('light') === light, theme === 'light')
      }
      for (const width of [1920, 1280, 1024, 853, 600]) {
        await page.setViewportSize({ width, height: Math.round(width * 9 / 16) + 120 })
        const tag = `${theme}@${width}`
        const rows = await collect()
        check(rows, tag)
        await reachable(tag)
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `${tag}: horizontal overflow`)
        assert.equal(await page.locator('body > header > button:not([hidden]):not(#fresh):not(#index-preview-open)').count(), 0, `${tag}: stray header button`)
        report.push({ theme, width, commands: rows })
      }
    }
    // The command set must not change with theme or width.
    const sig = r => r.commands.map(c => `${c.surface}:${c.key}:${c.menu}`).sort().join('|')
    for (const r of report) assert.equal(sig(r), sig(report[0]), `command set differs at ${r.theme}@${r.width}`)
    assert.deepEqual(errors, [])
    if (out) {
      mkdirSync(out, { recursive: true })
      const merged = report[0].commands.map(c => {
        const { destination, target, condition } = LISTED.get(c.key)
        return { ...c, destination, target, condition }
      })
      writeFileSync(join(out, 'command-inventory.json'), JSON.stringify(merged, null, 2))
    }
    console.log(`PASS: ${report[0].commands.length} commands, no duplicates/omissions across ${report.length} theme x width combinations`)
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
