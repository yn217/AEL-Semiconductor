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

const pinStart=source.indexOf("$('pin').onclick=()=>{")
const pinEnd=source.indexOf("$('candidate-preview').onclick",pinStart)
assert.ok(pinStart>=0&&pinEnd>pinStart)
const previous={id:'REQ-previous'},current={id:'REQ-current'},pinButton={}
const pinEnv={follow:false,pinned:null,current,lastFollowedRtlOwner:previous,rightKind:'rtl',
  $:()=>pinButton,render(){}}
new Function('env',`with(env){${source.slice(pinStart,pinEnd)}}`)(pinEnv)
pinButton.onclick()
assert.equal(pinEnv.follow,false)
assert.equal(pinEnv.pinned,previous)
pinButton.onclick()
assert.equal(pinEnv.pinned,null)
assert.equal(pinEnv.follow,false)
