import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

const source=readFileSync(new URL('../viewer/app/app.js',import.meta.url),'utf8')
const start=source.indexOf('function chooseLinkedRequirement(')
const end=source.indexOf('// The published snapshot array',start)
assert.ok(start>=0&&end>start)
const env={db:new Map([['SPEC',{artifactKind:'spec'}]]),hitArtifact:'SPEC',hitFromSearch:false,
  mounted:new Map([['spec',{art:'SPEC'}]]),preserveSpecScroll:false,preserveRTLScroll:false,
  choose(){},matchMedia:()=>({matches:false}),setMobilePane(){}}
new Function('env',`with(env){${source.slice(start,end)};return chooseLinkedRequirement}`)(env)({id:'REQ'})
assert.equal(env.preserveSpecScroll,true)
env.preserveSpecScroll=false;env.mounted.set('spec',{art:'other'})
new Function('env',`with(env){${source.slice(start,end)};return chooseLinkedRequirement}`)(env)({id:'REQ'})
assert.equal(env.preserveSpecScroll,false)
