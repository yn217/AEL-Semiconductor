import assert from 'node:assert/strict'
import {traceEndpointGroups} from '../viewer/rendering/trace-edges.mjs'

const anchor=(id,artifact)=>({id,artifact,valid:true,snapshot:{span:{startLine:1,endLine:1,startColumn:1,endColumn:2}}})
const source=anchor('S','SPEC')
const owner={id:'REQ',sourceAnchors:['S']}
const ref={t:{id:'T',reviewState:'approved'},node:owner}
const targets=Array.from({length:100000},(_,i)=>({anchor:anchor('D'+i,'RTL'),refs:[ref]}))
let checks=0
const hidden=traceEndpointGroups({targets},owner,()=>source,{artifact:'RTL',acceptDest:()=>{checks++;return false}})
assert.equal(hidden.overflow,true)
assert.equal(hidden.groups.length,0)
assert.ok(checks<=4096,`too many geometry checks: ${checks}`)

let lookups=0
const manySources={...owner,sourceAnchors:Array.from({length:100000},(_,i)=>'S'+i)}
const hiddenSources=traceEndpointGroups({targets:[{anchor:targets[0].anchor,refs:[{...ref,node:manySources}]}]},
  manySources,()=>{lookups++;return source},{artifact:'RTL',acceptSource:()=>false})
assert.equal(hiddenSources.overflow,true)
assert.ok(lookups<=4096,`too many source lookups: ${lookups}`)

const visible=traceEndpointGroups({targets:targets.slice(0,1)},owner,()=>source,{artifact:'RTL'})
assert.equal(visible.overflow,false)
assert.equal(visible.groups[0].sources[0].id,'S')
assert.equal(visible.groups[0].destinations[0].id,'D0')
console.log('trace work budget passed')
