import assert from 'node:assert/strict'
import {configurationRows,findingRows} from '../viewer/features/contracts/configuration-contract.mjs'

const found=findingRows({findings:[
  {kind:'parameter',name:'P-DEPTH',legalStatus:'unknown',reason:'no default and no override'},
  {kind:'constraint',index:0,ref:'C-MIN',legalStatus:'unknown',reason:'min depth',detail:'no predicate text'}]})
assert.deepEqual(found[0].cells,['パラメータ P-DEPTH','未判定','no default and no override'])
assert.deepEqual(found[1].cells,['制約 C-MIN','未判定','min depth / no predicate text'])
assert.deepEqual(findingRows({findings:[]})[0].cells,['指摘なし'])

const unknown=configurationRows({status:'unknown',reason:'elaboration unavailable: base'})
assert.deepEqual(unknown[0].cells,['未判定','elaboration unavailable: base'])

const rows=configurationRows({status:'compared',
  parameters:[{path:'top',name:'DEPTH',change:'changed',base:'1',target:'3'}],
  widths:[{path:'top.u',port:'wp',change:'changed',baseWidth:1,targetWidth:2},{path:'top.u',port:'q',change:'unknown',baseWidth:null,targetWidth:null}],
  instances:{added:['top.x'],removed:[],unselected:['top.big']},
  obligations:[{id:'O1',base:'runPresent',target:'notExecuted'},{id:'O2',base:'unknown',target:'undecided'}],
  evidence:[{id:'R2',freshness:'stale',counts:false}]})
const by=Object.fromEntries(rows.map(r=>[r.id,r.cells]))
assert.deepEqual(by['top.u.wp'],['top.u.wp','changed','1','2'])
assert.deepEqual(by['top.u.q'],['top.u.q','未判定','未判定','未判定'])
assert.deepEqual(by.O1,['O1','','現行の実行あり(義務との対応は未確認)','未実施'])
assert.deepEqual(by.O2,['O2','','未判定','適用未決'])
assert.equal(by.R2[3],'現行ではない')
assert.equal(by['top.big'][1],'unselected')
assert.equal(configurationRows({status:'compared',parameters:[],widths:[],instances:{added:[],removed:[],unselected:[]},obligations:[],evidence:[]})[0].id,'none')
const scoped=configurationRows({status:'compared',parameters:[],widths:[],instances:{added:[],removed:[],unselected:[]},
  obligations:[],evidence:[],requirements:[{id:'REQ-ONE',change:'changed',base:'applicable',target:'notApplicable',baseRecord:{condition:'p1'}}]})
assert.deepEqual(scoped[0].cells,['REQ-ONE','changed','対象','対象外'])
assert.equal(scoped[0].detail,'p1')
assert.equal(configurationRows({status:'compared',parameters:[],widths:[],instances:{added:[],removed:[],unselected:[]},
  obligations:[],evidence:[],requirementsStatus:'unknown'})[0].id,'requirements-unknown')
console.log('configuration contract viewer rows: ok')
