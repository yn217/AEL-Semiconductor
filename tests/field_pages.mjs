import assert from 'node:assert/strict'
import {fieldPage,tracesForField} from '../viewer/field-pages.mjs'

const links=Array.from({length:47},(_,i)=>i)
const first=fieldPage(links), second=fieldPage(links,20), last=fieldPage(links,40)
assert.deepEqual([...first.items,...second.items,...last.items],links)
assert.equal(first.previous,null)
assert.equal(second.previous,0)
assert.equal(last.next,null)
assert.equal(fieldPage(links,1000).start,40)
assert.equal(fieldPage([]).total,0)
const traces=[{from:{fieldId:'A'}},{from:{fieldId:'B'}}]
assert.equal(tracesForField(traces,'A').length,1)
traces.push({from:{fieldId:'A'}})
assert.equal(tracesForField(traces,'A').length,2)
assert.deepEqual(tracesForField(traces,'C'),[])
console.log('Verification field pages OK')
