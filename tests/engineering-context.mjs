import assert from 'node:assert/strict'
import {WORK_AREAS,contextKey,sourcePage} from '../viewer/features/workflow/engineering-context.mjs'

assert.equal(WORK_AREAS.length,6)
assert.notEqual(contextKey({snapshotId:'a',profileId:'p',requirementId:'R'}),
  contextKey({snapshotId:'b',profileId:'p',requirementId:'R'}))
const anchor={span:{startLine:10,startColumn:4,endLine:28,endColumn:12}}
assert.deepEqual(sourcePage(anchor),{startLine:10,startColumn:4,endLine:18,endColumn:1,previous:null,next:18})
assert.deepEqual(sourcePage(anchor,26),{startLine:26,startColumn:1,endLine:28,endColumn:12,previous:18,next:null})
assert.equal(sourcePage(anchor,29),null)
assert.equal(sourcePage({span:{startLine:0,endLine:1}}),null)
