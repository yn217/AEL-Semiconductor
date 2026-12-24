// Opt-in interval-index benchmark: node tests/span_index_scale.mjs [count].
import {buildSpanIndexes, anchorsAt, anchorsPageAt, hasAnchorAt} from '../viewer/rendering/span-index.js'
import {performance} from 'node:perf_hooks'

const count = Number(process.argv[2] || 100_000)
let seed = 0x51A7
const random = max => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return seed % max
}
const records = Array.from({length: count}, (_, i) => {
  const startLine = 1 + random(1_000_000)
  const spanLength = 1 + random(200)
  return {kind: 'Anchor', id: `ANC-${String(i).padStart(8, '0')}`, artifact: 'ART-RTL', valid: true,
    snapshot: {span: {startLine, endLine: startLine + spanLength - 1}}}
})
const start = performance.now()
const index = buildSpanIndexes(records).get('ART-RTL')
const buildMs = performance.now() - start
const samples = []
for (let i = 0; i < 300; i++) {
  const line = 1 + random(1_000_000)
  const queryStart = performance.now()
  const actual = anchorsAt(index, line).map(anchor => anchor.id).sort()
  samples.push(performance.now() - queryStart)
  const expectedRows = records.filter(anchor => anchor.snapshot.span.startLine <= line
      && anchor.snapshot.span.endLine >= line).sort((a,b)=>a.snapshot.span.startLine-b.snapshot.span.startLine
        ||a.snapshot.span.endLine-b.snapshot.span.endLine||a.id.localeCompare(b.id))
  const expected = expectedRows.map(anchor => anchor.id).sort()
  if (actual.length !== expected.length || actual.some((id, at) => id !== expected[at]))
    throw Error(`interval query mismatch at line ${line}`)
  const page = anchorsPageAt(index,line,7,13)
  if (page.total !== expected.length || page.items.map(anchor => anchor.id).join(',')
      !== expectedRows.slice(7,20).map(anchor=>anchor.id).join(','))
    throw Error(`interval page mismatch at line ${line}`)
  if (hasAnchorAt(index,line) !== (expected.length > 0)) throw Error(`interval existence mismatch at line ${line}`)
}
samples.sort((a, b) => a - b)
const denseRecords=Array.from({length:10_000},(_,i)=>({kind:'Anchor',id:`DENSE-${i}`,artifact:'ART-DENSE',valid:true,
  snapshot:{span:{startLine:500_000,endLine:600_000}}}))
const dense=buildSpanIndexes(denseRecords).get('ART-DENSE')
const denseStart=performance.now(),densePage=anchorsPageAt(dense,550_000,9_900,64)
const densePageMs=performance.now()-denseStart
if(densePage.total!==10_000||densePage.items.length!==64)throw Error('dense interval page mismatch')
if(anchorsPageAt(dense,550_000,10_000,64).items.length!==0)throw Error('dense interval tail mismatch')
console.log(`anchors=${count} build_ms=${buildMs.toFixed(2)} lookup_p50_ms=${samples[149].toFixed(4)} lookup_p95_ms=${samples[284].toFixed(4)} lookup_max_ms=${samples.at(-1).toFixed(4)} queries=300 exact=PASS dense_anchors=10000 dense_page_ms=${densePageMs.toFixed(3)} page_size=${densePage.items.length}`)
