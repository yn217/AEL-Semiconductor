import assert from 'node:assert/strict'
import {columnHighlightParts} from '../viewer/features/spec-rtl/code-viewer.mjs'

const span={startLine:2,endLine:2,startColumn:102,endColumn:104}
assert.deepEqual(columnHighlightParts('a🙂信号z',101,span,2),['a','🙂信','号z'])
assert.deepEqual(columnHighlightParts('a🙂信号z',101,span,1),['a🙂信号z','',''])
assert.deepEqual(columnHighlightParts('a🙂信号z',110,span,2),['a🙂信号z','',''])
