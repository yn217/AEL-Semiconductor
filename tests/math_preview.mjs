import assert from 'node:assert/strict'
import {mathExpressions,renderMath,extractMathBlock} from '../viewer/rendering/math-preview.mjs'
import {markdownFenceRows} from '../viewer/rendering/markdown-line.js'

assert.deepEqual(mathExpressions('条件 $x_i^2$ と $$\\frac{a}{b}$$'),['x_i^2','\\frac{a}{b}'])
assert.deepEqual(mathExpressions('\\$not math and $unfinished'),[])
const math=renderMath('\\frac{x_i^2}{\\sqrt{\\alpha+1}}')
for(const tag of ['math','mfrac','msubsup','msqrt','mi','mn'])assert.ok(math.includes('<'+tag))
assert.ok(math.includes('α'))
assert.ok(!renderMath('<script>').includes('<script>'))
for(const invalid of ['\\href{x}{y}','x^{','x^^2','{'.repeat(40)+'x'+'}'.repeat(40),'x'.repeat(2049)])
  assert.throws(()=>renderMath(invalid))
assert.equal(extractMathBlock(['$$','\\frac{a}','{b}','$$']), '\\frac{a}\n{b}')
assert.throws(()=>extractMathBlock(['$$','x','$$'],[12],10))
assert.throws(()=>extractMathBlock(['$$','x']))
const blocks=markdownFenceRows(['inside','$$','after','$$','x','$$'],100,{math:true})
assert.deepEqual([...blocks.mathStarts],[103])
assert.ok(blocks.has(100)&&blocks.has(101)&&!blocks.has(102))
console.log('Math preview: PASS')
