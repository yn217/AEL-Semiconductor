import assert from 'node:assert/strict'
import {svLineTokens,packSvAnalysis,unpackSvAnalysis,createSvSliceRenderer,renderSvSlice} from '../viewer/rendering/sv-lex.mjs'

const text='assign x = 8\'hff; /* comment */ assign y = "test";'
const tokens=svLineTokens(text)
const packed=unpackSvAnalysis(packSvAnalysis({states:[{}],tokens:[tokens]})).tokens[0]
const escape=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;')
for(const list of [tokens,packed]){
  const render=createSvSliceRenderer(text,list,escape)
  // Adjacent cuts inside tokens, gaps, then backward and overlapping seeks.
  for(const [a,b] of [[0,3],[3,12],[12,20],[20,35],[35,text.length],[2,9],[5,15],[0,text.length]])
    assert.equal(render(a,b),renderSvSlice(text,list,a,b,escape),a+':'+b)
}
console.log('SV slice cursor: PASS')
