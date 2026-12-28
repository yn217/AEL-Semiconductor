// Focused DIR-04 browser check of the live static routes and module graph.
const assert = require('node:assert/strict')
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const {spawn, execFileSync} = require('node:child_process')
const {mkdtempSync, mkdirSync, rmSync} = require('node:fs')
const {tmpdir} = require('node:os')
const {resolve} = require('node:path')
const {createInterface} = require('node:readline')

async function main() {
  const root = resolve(__dirname, '..'), temp = mkdtempSync(resolve(tmpdir(), 'sael-dir04-'))
  const python = process.env.AEL_PYTHON || 'python'
  let server, browser, lines
  try {
    const project = resolve(temp, 'project')
    execFileSync(python, [resolve(__dirname, 'multi_file_fixture.py'), project], {cwd: root})
    server = spawn(python, ['-u', '-c',
      'import os; from serve import run; run(project=os.environ["AEL_FIXTURE"],port=0)'],
      {cwd: root, env: {...process.env, AEL_FIXTURE: project}})
    lines = createInterface({input: server.stdout})
    const url = await new Promise((ok, fail) => {
      const timer = setTimeout(() => fail(Error('Server startup timed out')), 30000)
      server.once('error', fail)
      server.once('exit', code => fail(Error('Server exited ' + code)))
      lines.on('line', line => {
        const match = line.match(/http:\/\/127\.0\.0\.1:\d+\//)
        if (match) { clearTimeout(timer); ok(match[0]) }
      })
    })
    browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE || undefined,
      args: ['--no-sandbox']})
    for (const scheme of ['light', 'dark']) {
      const page = await browser.newPage({colorScheme: scheme, viewport: {width: 1600, height: 900}})
      const errors = []
      page.on('pageerror', error => errors.push(error.message))
      await page.goto(url)
      await page.locator('#jump option[value="REQ-FIFO-003"]').waitFor({state: 'attached'})
      const result = await page.evaluate(async () => {
        const alias = await fetch('/multi-pane-panel.mjs')
        const canonical = await fetch('/components/multi-pane-panel.mjs')
        const editor = await import('/features/spec-rtl/spec-editor.mjs')
        return {alias: alias.status, canonical: canonical.status,
          same: await alias.text() === await canonical.text(), editor: !!editor}
      })
      assert.deepEqual(result, {alias: 200, canonical: 200, same: true, editor: true})
      assert.deepEqual(errors, [])
      if (process.env.AEL_DIR04_EVIDENCE) {
        const out = resolve(process.env.AEL_DIR04_EVIDENCE)
        mkdirSync(out, {recursive: true})
        await page.screenshot({path: resolve(out, 'dir04-' + scheme + '.png')})
      }
      await page.close()
    }
    console.log('DIR-04 live routes passed in light and dark modes.')
  } finally {
    if (browser) await browser.close()
    if (lines) lines.close()
    if (server) server.kill()
    rmSync(temp, {recursive: true, force: true, maxRetries: 5, retryDelay: 100})
  }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
