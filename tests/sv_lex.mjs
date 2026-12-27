import assert from 'node:assert/strict'
import {svWindowTokens,svWindowAnalysis,svLineTokens,renderSvSlice,packSvAnalysis,unpackSvAnalysis} from '../viewer/rendering/sv-lex.mjs'

const rows=['module fifo; /* assign','logic */ assign x = "if // text"; // begin',
  'logic [7:0] x = 8\'hff; $display("😀");']
const tokens=svWindowTokens(rows)
const kinds=i=>tokens[i].map(t=>[rows[i].slice(t.start,t.end),t.kind])
assert.deepEqual(kinds(0),[['module','keyword'],['/* assign','comment']])
assert.deepEqual(kinds(1),[['logic */','comment'],['assign','keyword'],['"if // text"','string'],['// begin','comment']])
assert.ok(kinds(2).some(([text,kind])=>text==="8'hff"&&kind==='number'))
assert.ok(kinds(2).some(([text,kind])=>text==='$display'&&kind==='system'))
const escape=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
assert.equal(renderSvSlice('/* <x> */',[{start:0,end:9,kind:'comment'}],3,6,escape),
  '<span class="sv-comment">&lt;x&gt;</span>')
assert.equal(renderSvSlice(rows[0],tokens[0],0,3,escape),'<span class="sv-keyword">mod</span>')
const continued=['string s = "if \\', 'else"; \\module//name ; assign x = 1;']
const continuation=svWindowTokens(continued)
assert.deepEqual(continuation[1].map(t=>[continued[1].slice(t.start,t.end),t.kind]),
  [['else"','string'],['assign','keyword'],['1','number']])
const full=svWindowAnalysis(['/* open','logic','*/ assign x = 1;'])
const tail=svWindowAnalysis(['logic','*/ assign x = 1;'],full.states[1])
assert.deepEqual(tail.tokens,full.tokens.slice(1))
assert.equal(full.states[1].block,true)
const unpacked=unpackSvAnalysis(packSvAnalysis(full))
assert.deepEqual(unpacked.finalState,full.finalState)
assert.deepEqual(svWindowAnalysis(['/* open']).finalState,{block:true,string:false})
// Repeated text in different lexical states must retain its own coloring.
const repeated=['logic x;','/* open','logic x;','logic x;','*/','logic x;']
const state={block:false,string:false}, independent=repeated.map(row=>svLineTokens(row,state))
const cached=svWindowAnalysis(repeated)
assert.deepEqual(cached.tokens,independent)
assert.deepEqual(cached.finalState,state)
const wire=unpackSvAnalysis(packSvAnalysis(cached))
for(let i=0;i<repeated.length;i++)
  assert.equal(renderSvSlice(repeated[i],wire.tokens[i],0,repeated[i].length,escape),
    renderSvSlice(repeated[i],independent[i],0,repeated[i].length,escape))
assert.deepEqual(unpacked.states,full.states)
for(let i=0;i<3;i++)for(let start=0;start<20;start++)
  assert.equal(renderSvSlice(['/* open','logic','*/ assign x = 1;'][i],unpacked.tokens[i],start,start+5,escape),
    renderSvSlice(['/* open','logic','*/ assign x = 1;'][i],full.tokens[i],start,start+5,escape))
