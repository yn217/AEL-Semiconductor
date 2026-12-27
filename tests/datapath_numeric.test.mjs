import assert from 'node:assert/strict'
import {formatNumeric,traceRow,numericRows} from '../viewer/features/contracts/datapath-numeric.mjs'

// radix switching, boundaries
assert.equal(formatNumeric(-128,8,'signed'),'-128')
assert.equal(formatNumeric(-128,8,'unsigned'),'128')
assert.equal(formatNumeric(-128,8,'hex'),'0x80')
assert.equal(formatNumeric(127,8,'signed'),'127')
assert.equal(formatNumeric(255,8,'signed'),'-1')
assert.equal(formatNumeric(64,8,'real',4),'4')
assert.equal(formatNumeric(0xAB,8,'hex'),'0xab')
// unknown stays unknown
assert.equal(formatNumeric(null,8,'hex'),'unknown')
assert.equal(formatNumeric(256,8,'hex'),'unknown')
assert.equal(formatNumeric(-129,8,'signed'),'unknown')
assert.equal(formatNumeric(1,0,'hex'),'unknown')
assert.equal(formatNumeric(1,'unknown','hex'),'unknown')
assert.equal(formatNumeric(1,8,'octal'),'unknown')
assert.equal(formatNumeric('x',8,'hex'),'unknown')
assert.equal(formatNumeric(1,8,'real',-1),'unknown')
assert.equal(formatNumeric(64,8,'real'),'unknown')
assert.equal(traceRow({input:64,width:8},'real').input,'unknown')
assert.deepEqual(traceRow({input:3,intermediate:null,expected:5,actual:200,width:8},'unsigned'),{input:'3',intermediate:'unknown',expected:'5',actual:'200'})

// view rows
const ok={status:'ok',snapshotId:'s',profileId:'p',excluded:2,
  stages:[{id:'ST1',operation:'MAC',widths:{A:8,Y:18},status:'resolved'},{id:'ST2',operation:'unknown',widths:{Z:'unknown'},status:'unknown'}],
  operations:[{id:'OP1',expression:'sum(a*b)',operandWidths:{A:8},resultWidth:18,referenceModelRef:'REF1',anchor:{id:'AN1'}},
    {id:'OP2',expression:'unknown',operandWidths:{},resultWidth:'unknown',referenceModelRef:'unknown',anchor:null}],
  traceRows:[{id:'T1',width:8,input:-128,intermediate:null,expected:300,actual:-128}]}
const by=r=>Object.fromEntries(numericRows(ok,r).map(x=>[x.id,x.cells]))
let m=by('signed')
assert.deepEqual(m.ST1,['ST1','MAC','A:8bit, Y:18bit','確定'])
assert.deepEqual(m.ST2,['ST2','未判定','Z:未判定','未判定'])
assert.equal(m.OP1[2],'A:8bit → 18bit')
assert.equal(m.OP1[3],'参照モデル: REF1 / RTL: AN1')
assert.equal(m.OP2[1],'未判定')
assert.deepEqual(m['OP1-rule'],['OP1 規則','未判定','未判定項目: 未判定',''])
assert.deepEqual(numericRows({status:'ok',stages:[],operations:[{id:'OP3',unresolved:[],rules:[{name:'rounding',value:'nearest-even'},{name:'overflowPolicy',value:'unknown'}]}]}).find(r=>r.id==='OP3-rule').cells,
  ['OP3 規則','rounding: nearest-even / overflowPolicy: 未判定','未判定項目: なし',''])
assert.equal(m.OP2[2],'未判定 → 未判定')
assert.equal(m.OP2[3],'参照モデル: 未判定 / RTL: 未判定')
assert.deepEqual(m.T1,['T1','入力 -128 / 中間 unknown','期待 unknown','実測 -128'])
m=by('hex')
assert.equal(m.T1[1],'入力 0x80 / 中間 unknown')
assert.equal(m.excluded[1],'別profile/版の記録 2 件')

// whole-view unknown / missing
assert.equal(numericRows({status:'unknown',reason:'no numeric records for this snapshot/profile'})[0].cells[0],'未判定')
assert.equal(numericRows(null)[0].cells[1],'取得できません')
assert.equal(numericRows({status:'ok',stages:[],operations:[],excluded:0})[0].id,'none')
console.log('datapath numeric viewer rows: ok')
