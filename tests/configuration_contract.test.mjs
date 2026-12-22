import assert from 'node:assert/strict'
import {configurationRows} from '../viewer/features/contracts/configuration-contract.mjs'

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
console.log('configuration contract viewer rows: ok')
