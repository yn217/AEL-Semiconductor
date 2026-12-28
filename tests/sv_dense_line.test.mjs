import assert from 'node:assert/strict'
import {svWindowAnalysis,svLineTokens,packSvAnalysis,unpackSvAnalysis} from '../viewer/rendering/sv-lex.mjs'
import {analyzeSvCooperatively,createSvRowCache} from '../viewer/rendering/sv-lex-jobs.mjs'

const rows=['assign x = 1; '.repeat(20000)+'/* open','still comment */ assign q = 1;']
const result=svWindowAnalysis(rows)
assert.deepEqual(result.tokens[0],[])
assert.equal(result.states[1].block,true)
assert.equal(result.tokens[1][0].kind,'comment')
assert.equal(result.finalState.block,false)
assert.deepEqual(result.denseRows,[true,false])
assert.deepEqual(unpackSvAnalysis(packSvAnalysis(result)).denseRows,result.denseRows)
const cooperative=await analyzeSvCooperatively(rows,{},null,async()=>{})
assert.deepEqual(cooperative,result)
const cache=createSvRowCache((r,s)=>svWindowAnalysis(r,s))
assert.deepEqual((await cache.prepare(rows)).denseRows,[true,false])
assert.deepEqual((await cache.prepare(rows)).denseRows,[true,false])
const state={block:false}
assert.deepEqual(svLineTokens('/* open',state,0),[])
assert.equal(state.block,true)
