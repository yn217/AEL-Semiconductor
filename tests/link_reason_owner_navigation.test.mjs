import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const source=readFileSync(new URL('../viewer/app/app.js',import.meta.url),'utf8')
const start=source.indexOf('async function openLinkReasonOwner('),end=source.indexOf('async function showLinkReasons(',start)
assert.ok(start>=0&&end>start)
const events=[],env={raw:false,preserveRTLScroll:false,reasonsDialog:{close:()=>events.push('close')},
  reasonsRequest:{abort:()=>events.push('abort')},openCatalogItem:async id=>{events.push(id);return true}}
const open=new Function('env',`with(env){${source.slice(start,end)};return openLinkReasonOwner}`)(env)
assert.equal(await open('REQ-1'),true)
assert.deepEqual(events,['close','abort','REQ-1'])
assert.equal(env.raw,true);assert.equal(env.preserveRTLScroll,true)
assert.equal(await open(null),false)
