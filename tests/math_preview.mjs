import assert from 'node:assert/strict'
import {mathExpressions,renderMath} from '../viewer/math-preview.mjs'

assert.deepEqual(mathExpressions('条件 $x_i^2$ と $$\\frac{a}{b}$$'),['x_i^2','\\frac{a}{b}'])
assert.deepEqual(mathExpressions('\\$not math and $unfinished'),[])
const math=renderMath('\\frac{x_i^2}{\\sqrt{\\alpha+1}}')
for(const tag of ['math','mfrac','msubsup','msqrt','mi','mn'])assert.ok(math.includes('<'+tag))
assert.ok(math.includes('α'))
assert.ok(!renderMath('<script>').includes('<script>'))
for(const invalid of ['\\href{x}{y}','x^{','x^^2','{'.repeat(40)+'x'+'}'.repeat(40),'x'.repeat(2049)])
  assert.throws(()=>renderMath(invalid))
console.log('Math preview: PASS')
