import assert from 'node:assert/strict'
import {antecedentReport,matchingAssertions} from '../viewer/features/gap-review/antecedent-coverage.mjs'
import {readFileSync} from 'node:fs'

const report=JSON.parse(readFileSync(new URL('../evidence/core/fifo-sva-coverage.json',import.meta.url)))
assert.equal(antecedentReport(report).length,14)
assert.deepEqual(antecedentReport({metric:'posedge_antecedent_hits',counts:{a_zero:0}}),[{name:'a_zero',count:0}])
for(const value of [null,{}, {...report,metric:'functional'}, {...report,counts:[]},
  {...report,counts:{a_bad:-1}}, {...report,counts:{a_bad:1.5}}, {...report,counts:{'<script>':1}}])
  assert.equal(antecedentReport(value),null)
const span={startLine:4,endLine:5}
assert.deepEqual(matchingAssertions([{kind:'assert',name:'a_test',span},{kind:'property',name:'a_test',span},
  {kind:'assert',name:'a_test_more',span},{kind:'assert',name:'a_test'}],'a_test'),[{kind:'assert',name:'a_test',span}])
console.log('Antecedent coverage: PASS')
