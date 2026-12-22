import assert from 'node:assert/strict'
import {createSourceActionSelection} from '../viewer/features/spec-rtl/source-window.mjs'

const selections=createSourceActionSelection()
const review={},manual={},old={range:'old'},live={range:'live'}
let reads=0
const capture=()=>{reads++;return live}

selections.remember(review,old)
assert.equal(selections.take(review,capture),old)
assert.equal(reads,0)
assert.equal(selections.take(review,capture),live)

selections.remember(review,old)
assert.equal(selections.take(manual,capture),live)
assert.equal(selections.take(review,capture),live)

selections.remember(manual,old)
selections.clear() // canceled pointer press or keyboard activation
assert.equal(selections.take(manual,capture),live)
selections.remember(manual,null)
assert.equal(selections.take(manual,capture),live)
assert.equal(reads,5)
