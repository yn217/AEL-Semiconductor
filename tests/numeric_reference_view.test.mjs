import assert from 'node:assert/strict'
import {numericRows} from '../viewer/features/contracts/datapath-numeric.mjs'

const rows=numericRows({status:'ok',operations:[{
  id:'OP',anchor:{id:'A',anchorKind:'sv_ast'},referenceModelRef:'V',
  referenceModel:{modelVersion:'v1',precision:'int18',inputDigest:'abc'},
  intermediateDataTypes:{I:{width:18}}
}]})
assert.match(rows.find(r=>r.id==='OP').cells[3],/RTL: A/)
assert.deepEqual(rows.find(r=>r.id==='OP-reference').cells,
  ['OP 中間・参照','中間型 I {width=18}','参照モデル版 v1','精度 int18 / 入力digest abc'])
