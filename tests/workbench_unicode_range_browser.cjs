/** Browser regression: real FIFO source, with two disposable Unicode/CRLF controls. */
const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { spawn } = require('node:child_process')
const { cp, mkdtemp, readFile, rm, writeFile } = require('node:fs/promises')
const { tmpdir } = require('node:os')
const { basename, join, resolve } = require('node:path')
const { createInterface } = require('node:readline')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

const root = resolve(__dirname, '..')
const fixture = join(root, 'examples', 'sync_fifo')
const rtlPath = join('rtl', 'sync_fifo.sv')
const artifact = join('.sael', 'artifacts', 'ART-RTL.json')
const anchor = join('.sael', 'anchors', 'ANC-RTL-RD-DATA.json')
const statement = 'rd_data <= mem[rd_ptr];'
const hash = bytes => createHash('sha256').update(bytes).digest('hex')
const save = (path, value) => writeFile(path, JSON.stringify(value, null, 2) + '\n')

async function makeVariant(tmp, mode) {
  const project = join(tmp, mode)
  await cp(fixture, project, {recursive:true, filter:path =>
    !['.sael-cache', '.sael-workbench', '__pycache__'].includes(basename(path))})
  const old = await readFile(join(project, rtlPath), 'utf8')
  const target = '        ' + statement
  assert.equal(old.split(target).length, 2)
  assert.equal(Buffer.byteLength(old.slice(0, old.indexOf(statement))), 1488)
  const shifted = mode !== 'encoding'
  const shift = shifted ? '        // source line shift\n' : ''
  const changed = old.replace(target, shift + '        /*順😀*/ ' + statement).replace(/\n/g, '\r\n')
  const start = changed.indexOf(statement)
  const prefix = changed.slice(changed.lastIndexOf('\n', start) + 1, start)
  const offset = shifted ? 1579 : 1549
  assert.deepEqual([Buffer.byteLength(changed.slice(0,start)), Array.from(prefix).length+1, prefix.length+1],
    [offset,16,17])
  assert.equal(Buffer.from(changed).subarray(offset,offset+23).toString(), statement)
  if (mode === 'base') return project
  await writeFile(join(project, rtlPath), changed)
  const file = JSON.parse(await readFile(join(project,artifact),'utf8'))
  file.contentHash = hash(changed)
  await save(join(project,artifact), file)
  if (mode !== 'stale') {
    const line = shifted ? 51 : 50
    const record = JSON.parse(await readFile(join(project,anchor),'utf8'))
    assert.equal(record.locator.textHash, hash(statement))
    record.snapshot = {contentHash:file.contentHash,
      span:{startLine:line, startColumn:16, endLine:line, endColumn:39}}
    await save(join(project,anchor), record)
  }
  return project
}

async function serve(project, verify) {
  const proc = spawn(process.env.AEL_PYTHON || 'python',
    ['-c','import sys; from serve import run; run(sys.argv[1], 0)',project], {cwd:root})
  const lines = createInterface({input:proc.stdout})
  let timer, stderr=''
  proc.stderr.on('data', data => {stderr = (stderr + data).slice(-4000)})
  const exited = new Promise(done => proc.once('close', done))
  try {
    const url = await new Promise((done, fail) => {
      timer = setTimeout(() => fail(Error('Server start timeout: ' + stderr)), 20000)
      proc.once('error', fail)
      proc.once('close', code => fail(Error('Server stopped: ' + code + ' ' + stderr)))
      lines.on('line', line => {
        const match = line.match(/^http:\/\/127\.0\.0\.1:\d+\//)
        if (match) done(match[0])
      })
    })
    clearTimeout(timer)
    await verify(url)
  } finally {
    clearTimeout(timer)
    lines.close()
    if (proc.exitCode === null) proc.kill()
    await exited
  }
}

async function check(browser, project, mode) {
  const page = await browser.newPage({viewport:{width:1440,height:900}})
  try {
    await serve(project, async url => {
      await page.goto(url)
      await page.locator('#jump option[value="REQ-FIFO-001"]').waitFor({state:'attached',timeout:45000})
      await page.locator('#jump').selectOption('REQ-FIFO-001')
      const candidate = page.locator('#links [data-id="ANC-RTL-RD-DATA"]')
      if (mode === 'stale') {
        await page.locator('#links small').filter({hasText:'未解決'}).first().waitFor()
        assert.equal(await candidate.count(),0)
        assert.match(await page.locator('#notice').innerText(), /版または範囲が一致しません/)
        return
      }
      await candidate.click()
      const line = mode === 'registered' ? 51 : 50
      const row = page.locator(`#rtl [data-source-line="${line}"][data-linked]`)
      await row.locator('mark').first().waitFor()
      assert.equal((await row.locator('mark').allTextContents()).join(''), statement)
      if (mode !== 'base') assert.match(await row.innerText(), /\/\*順😀\*\//)
      if (mode === 'registered') {
        assert.match(await page.locator('#rtl [data-source-line="50"]').innerText(), /source line shift/)
      }
      await page.waitForFunction(line => {
        const mark = document.querySelector(`#rtl [data-source-line="${line}"][data-linked] mark`)
        if (!mark) return false
        const range = mark.getBoundingClientRect()
        const rtl = document.getElementById('rtl').getBoundingClientRect()
        const points = [...document.querySelectorAll('.link-overlay > circle')]
          .filter(dot => dot.getClientRects().length && Number(dot.getAttribute('cx')) >= rtl.left)
        return points.length===1 && points.every(dot => {
          const x=Number(dot.getAttribute('cx')), y=Number(dot.getAttribute('cy'))
          return Math.abs(x-range.left)<2 && y>=range.top && y<=range.bottom
        })
      }, line, {timeout:8000})
    })
    console.log('PASS:',mode)
  } finally { await page.close() }
}

async function main() {
  const tmp = await mkdtemp(join(tmpdir(),'ael-unicode-'))
  try {
    const browser = await chromium.launch({
      executablePath:process.env.CHROMIUM_EXECUTABLE || undefined,
      args:process.env.CHROMIUM_EXECUTABLE ? ['--no-sandbox','--disable-gpu'] : [],
    })
    try {
      for (const mode of ['base','encoding','registered','stale'])
        await check(browser,await makeVariant(tmp,mode),mode)
    } finally { await browser.close() }
  } finally { await rm(tmp,{recursive:true,force:true}) }
}
main().catch(error=>{console.error(error);process.exitCode=1})
