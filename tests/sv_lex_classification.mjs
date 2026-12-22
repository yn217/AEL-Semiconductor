import assert from 'node:assert/strict'
import {svWindowAnalysis,packSvAnalysis,unpackSvAnalysis,renderSvSlice} from '../viewer/rendering/sv-lex.mjs'

const rows=[
  "logic [7:0] data = 8'hAF; `WIDTH `define FOO",
  'string s = "`MACRO logic"; // `COMMENT int',
  '/* bit `NO',
  "*/ int value = '0; bit flag = 'x; $display(s);",
  '\\logic `REAL'
]
const analysis=svWindowAnalysis(rows)
const kinds=analysis.tokens.map((tokens,i)=>tokens.map(t=>[rows[i].slice(t.start,t.end),t.kind]))
assert.deepEqual(kinds[0].filter(([,k])=>k==='type'||k==='macro'||k==='number'),
  [['logic','type'],['7','number'],['0','number'],["8'hAF",'number'],['`WIDTH','macro'],['`define','macro']])
assert.deepEqual(kinds[1].filter(([,k])=>k==='macro'),[])
assert.deepEqual(kinds[2].filter(([,k])=>k==='macro'),[])
assert.ok(kinds[3].some(([s,k])=>s==="'0"&&k==='number'))
assert.ok(kinds[3].some(([s,k])=>s==="'x"&&k==='number'))
assert.deepEqual(kinds[4].filter(([,k])=>k==='type'||k==='macro'),[['`REAL','macro']])
const packed=unpackSvAnalysis(packSvAnalysis(analysis))
for(let i=0;i<rows.length;i++)
  assert.equal(renderSvSlice(rows[i],packed.tokens[i],0,rows[i].length,s=>s),
    renderSvSlice(rows[i],analysis.tokens[i],0,rows[i].length,s=>s))
console.log('SV lexical types, macros and literals: PASS')
