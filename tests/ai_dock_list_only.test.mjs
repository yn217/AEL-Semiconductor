import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

const src=readFileSync(new URL('../viewer/features/ai-review/ai-review-dock.mjs',import.meta.url),'utf8')
assert.match(src,/from '\.\/ai-judgment-list\.mjs'/)
assert.match(src,/renderJudgmentList\(/)
for(const bad of ['fetch(','XMLHttpRequest','WebSocket','sendBeacon','textarea','type=\'file\'','/api/','connection.mjs',
  'createObjectURL','ai-question-preview','ai-answer-preview','FileReader','.files','ai-question-list'])
  assert.ok(!src.includes(bad),'dock must not contain '+bad)
assert.match(src,/aiDockPlacement/)
assert.match(src,/createAiDecisionSession/)
console.log('AI dock list only (static): PASS')
