import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createResponseGate,buildPatternEditorModel} from '../viewer/features/verification-plan/pattern-editor.mjs'

const load=id=>JSON.parse(readFileSync(new URL(`../examples/sync_fifo/.sael/patterns/${id}.json`,import.meta.url),'utf8'))
const a=load('VP-FIFO-003-01'),b=load('VP-FIFO-003-02')

// normal: the answer to the newest request is accepted
let g=createResponseGate()
let t=g.begin(a.id,a.revision??null)
assert.equal(g.accept(t,a),true)

// fault: delayed answer for a previously selected pattern is rejected after the selection changed
g=createResponseGate()
const t1=g.begin(a.id,a.revision??null),t2=g.begin(b.id,b.revision??null)
assert.equal(g.accept(t1,a),false)
assert.equal(g.accept(t2,b),true)
assert.equal(g.accept(t2,a),false)

// fault: same pattern, newer revision requested, late answer carries the old revision
g=createResponseGate()
const old=structuredClone(a);old.revision=1
const fresh=structuredClone(a);fresh.revision=2
const r1=g.begin(a.id,1),r2=g.begin(a.id,2)
assert.equal(g.accept(r1,old),false)
assert.equal(g.accept(r2,old),false)
assert.equal(g.accept(r2,fresh),true)
assert.equal(buildPatternEditorModel(fresh).header.revision,2)

// boundary: nothing requested, wrong kind, missing payload
g=createResponseGate()
assert.equal(g.accept(0,a),false)
t=g.begin(a.id)
assert.equal(g.accept(t,null),false)
assert.equal(g.accept(t,{kind:'Other',id:a.id}),false)
console.log('pattern editor response gate: PASS')
