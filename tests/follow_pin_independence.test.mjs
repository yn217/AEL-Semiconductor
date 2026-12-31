import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

const source=readFileSync(new URL('../viewer/app/app.js',import.meta.url),'utf8')
const start=source.indexOf("$('follow').onclick=()=>{")
const end=source.indexOf("$('rtl-sync-mode').onchange",start)
assert.ok(start>=0&&end>start)
const button={},pin={id:'REQ-1'}
const env={follow:true,pinned:pin,selectionSync:true,paneCenterEpochs:new Map(),
  centerPane:{cancel(){}},$:()=>button,render(){}}
new Function('env',`with(env){${source.slice(start,end)}}`)(env)
button.onclick()
assert.equal(env.follow,false)
assert.equal(env.pinned,pin)
