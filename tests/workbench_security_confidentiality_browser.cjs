/** Isolated browser exercise of the real diagnostic preview and Markdown renderer. */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const http = require('node:http')
const path = require('node:path')
const {execFileSync} = require('node:child_process')
let playwright
try { playwright = require(process.env.PLAYWRIGHT_MODULE || 'playwright') }
catch {
  const driver = execFileSync('python', ['-c',
    'import pathlib,playwright; print(pathlib.Path(playwright.__file__).parent / "driver" / "package")'], {encoding:'utf8'}).trim()
  playwright = require(driver)
}
const root = path.join(__dirname, '..', 'viewer')
const files = new Set(['/features/security-confidentiality.mjs', '/rendering/markdown-line.js'])
const html = `<!doctype html><meta charset="utf-8"><style>body{font:16px sans-serif;background:#18212b;color:white}body.light{background:white;color:#222}pre{white-space:pre-wrap}</style>
<p id="notice" role="alert"></p><div id="markdown"></div><main id="preview"></main>
<script type="module">
import {mountSecurityPreview} from '/features/security-confidentiality.mjs'
import {markdownLine} from '/rendering/markdown-line.js'
const notice=document.querySelector('#notice')
notice.textContent='Authorization: Basic abcdefg; api_key=secret-value; source unavailable'
document.querySelector('#markdown').innerHTML=markdownLine('<img src="https://example.invalid/x" onerror="window.injected=true">').html
mountSecurityPreview(document.querySelector('#preview'),{getEntries:()=>[notice.textContent]})
</script>`
const server = http.createServer((req,res) => {
  const url = new URL(req.url, 'http://localhost').pathname
  if (url === '/') { res.setHeader('content-type','text/html'); return res.end(html) }
  if (files.has(url)) { res.setHeader('content-type','text/javascript'); return res.end(fs.readFileSync(path.join(root,url.slice(1)))) }
  res.statusCode=404; res.end()
})
async function main() {
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  let browser
  try {
    browser=await playwright.chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']})
    const page=await browser.newPage(), external=[], errors=[]
    page.on('request',r=>{if(!r.url().startsWith('http://127.0.0.1:')&&!r.url().startsWith('blob:'))external.push(r.url())})
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto('http://127.0.0.1:'+server.address().port+'/')
    const save=page.getByRole('button',{name:'確認した診断を保存'})
    assert.equal(await save.isDisabled(),true)
    await page.getByRole('button',{name:'診断プレビュー'}).click()
    const text=await page.locator('#preview pre').innerText()
    assert.match(text,/\[REDACTED\]/); assert.doesNotMatch(text,/abcdefg|secret-value/)
    assert.equal(await page.locator('#markdown img, #markdown script').count(),0)
    assert.equal(await page.evaluate(()=>Boolean(window.injected)),false)
    assert.deepEqual(await page.evaluate(()=>[localStorage.length,sessionStorage.length]),[0,0])
    const download=page.waitForEvent('download'); await save.click()
    assert.equal((await download).suggestedFilename(),'sael-diagnostics.txt')
    assert.deepEqual(external,[]); assert.deepEqual(errors,[])
    if(process.env.SECURITY_SCREENSHOT_DIR) {
      fs.mkdirSync(process.env.SECURITY_SCREENSHOT_DIR,{recursive:true})
      for(const theme of ['dark','light']) {
        await page.evaluate(light=>document.body.classList.toggle('light',light),theme==='light')
        await page.screenshot({path:path.join(process.env.SECURITY_SCREENSHOT_DIR,'security-'+theme+'.png')})
      }
    }
  } finally { if(browser)await browser.close(); await new Promise(resolve=>server.close(resolve)) }
}
main().catch(error=>{console.error(error);process.exitCode=1})
