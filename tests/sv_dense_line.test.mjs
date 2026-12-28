import assert from 'node:assert/strict'
import {svWindowAnalysis,svLineTokens} from '../viewer/rendering/sv-lex.mjs'
import {analyzeSvCooperatively} from '../viewer/rendering/sv-lex-jobs.mjs'

const rows=['assign x = 1; '.repeat(20000)+'/* open','still comment */ assign q = 1;']
const result=svWindowAnalysis(rows)
assert.deepEqual(result.tokens[0],[])
assert.equal(result.states[1].block,true)
assert.equal(result.tokens[1][0].kind,'comment')
assert.equal(result.finalState.block,false)
const cooperative=await analyzeSvCooperatively(rows,{},null,async()=>{})
assert.deepEqual(cooperative,result)
const state={block:false}
assert.deepEqual(svLineTokens('/* open',state,0),[])
assert.equal(state.block,true)
