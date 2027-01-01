import assert from 'node:assert/strict'
import {interactionDependents} from '../viewer/features/operation-combination/interaction-legacy-editor.mjs'

const candidate={occurrences:[{id:'A',stepRef:'S',resourceLabels:['R']},{id:'B',stepRef:'T',resourceLabel:'R'}],
  expectations:[{id:'E',stepRef:'S'}],relations:[{from:'A',to:'B',fromEnd:'A'}],
  resourceRelations:[{leftLabel:'R',rightLabel:'Q'}]}
assert.deepEqual(interactionDependents(candidate,'steps','S'),['動作 A','期待値 E'])
assert.deepEqual(interactionDependents(candidate,'occurrences','A'),['時間関係 #1'])
assert.deepEqual(interactionDependents(candidate,'resourceBindings','R'),['動作 A','動作 B','資源関係 #1'])
assert.deepEqual(interactionDependents(candidate,'steps','unused'),[])
