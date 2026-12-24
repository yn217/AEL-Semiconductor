import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {buildPatternEditorModel,rowDetail,fieldJumpRequest} from '../viewer/features/verification-plan/pattern-editor.mjs'

const pattern=JSON.parse(readFileSync(new URL('../examples/sync_fifo/.sael/patterns/VP-FIFO-003-01.json',import.meta.url),'utf8'))

// normal
const m=buildPatternEditorModel(pattern,{profileId:'default'})
assert.equal(m.header.id,'VP-FIFO-003-01')
assert.equal(m.header.method,'simulation')
assert.equal(m.header.profileState,'match')
assert.equal(m.header.approval,'未判定')
assert.deepEqual(m.steps[0].checkpointIds,['CP-01','CP-02','CP-03'])
assert.equal(m.checkpoints[0].stimulusState,'ok')
assert.equal(m.checkpoints[0].checker,'未判定')
assert.deepEqual(m.checkpoints[1].obligationRefs,['OB-003-01-02'])

// profile difference / unknown profile
assert.equal(buildPatternEditorModel(pattern,{profileId:'other'}).header.profileState,'mismatch')
assert.equal(buildPatternEditorModel(pattern).header.profileState,'unknown')

// checker state only from explicit evidence
assert.equal(buildPatternEditorModel(pattern,{checkers:{'CP-01':'linked'}}).checkpoints[0].checker,'linked')
assert.equal(buildPatternEditorModel(pattern,{checkers:{'CP-01':'linked'}}).checkpoints[1].checker,'未判定')

// undefined / boundary: dangling and missing refs, empty expected, no repeat
const bad=structuredClone(pattern)
bad.expected[0].stimulusRef='ST-99';delete bad.expected[1].stimulusRef;bad.expected[2].expected=''
delete bad.stimulus[0].repeat
const b=buildPatternEditorModel(bad)
assert.equal(b.checkpoints[0].stimulusState,'dangling')
assert.equal(b.checkpoints[1].stimulusState,'missing')
assert.equal(b.checkpoints[2].expected,'TBD')
assert.equal(b.steps[0].repeat,null)
assert.deepEqual(b.steps[0].checkpointIds,['CP-03'])
assert.throws(()=>buildPatternEditorModel({kind:'Other'}))

// detail and field jumps
assert.equal(rowDetail(m,'checkpoint','CP-99'),null)
assert.ok(rowDetail(m,'checkpoint','CP-01').fields.some(f=>f.name==='expected'))
assert.deepEqual(fieldJumpRequest(m,'checkpoint','CP-01','expected','sva'),
  {patternId:'VP-FIFO-003-01',kind:'checkpoint',rowId:'CP-01',field:'expected',target:'sva'})
assert.equal(fieldJumpRequest(m,'checkpoint','CP-01','nope','source'),null)
assert.throws(()=>fieldJumpRequest(m,'step','ST-01','event','x'))
console.log('pattern editor model: PASS')
