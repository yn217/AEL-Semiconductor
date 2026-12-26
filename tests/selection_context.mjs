import assert from 'node:assert/strict'
import {createSelectionContext,describeSelection} from '../viewer/state/selection-context.mjs'

const c=createSelectionContext({project:'P',profile:'F',revisionId:'R'})
c.select('Requirement','REQ-A')
const a=c.begin('source')
c.select('Requirement','REQ-B')
c.select('Requirement','REQ-A')
assert.equal(c.accepts(a),false)
const b=c.begin('source'), newer=c.begin('source')
assert.equal(c.accepts(b),false)
assert.equal(c.accepts(newer),true)
c.mode('pattern')
assert.equal(c.accepts(newer),false)
assert.equal(describeSelection(c.value()),'F · REQ-A')
