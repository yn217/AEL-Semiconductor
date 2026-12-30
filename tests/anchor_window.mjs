import assert from 'node:assert/strict'
import {buildAnchorWindow} from '../viewer/features/spec-rtl/decoration-window.mjs'

const anchors=Array.from({length:5000},(_,i)=>({id:'A'+i,startLine:i+1,endLine:i+1}))
anchors.push({id:'wide',startLine:1,endLine:5000})
const index=await buildAnchorWindow(anchors)
assert.deepEqual(index.query(4000,4001).map(a=>a.id).sort(),['A3999','A4000','wide'])
const cancelled=new AbortController();cancelled.abort()
await assert.rejects(buildAnchorWindow(anchors,cancelled.signal),{name:'AbortError'})
