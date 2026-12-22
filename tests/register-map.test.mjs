import test from 'node:test'
import assert from 'node:assert/strict'
import {bandColumns,selectField,valueText} from '../viewer/features/contracts/register-map.mjs'
const view={registers:{R:{band:[{kind:'unspecified',msb:31,lsb:1,width:31,fields:[]},{kind:'field',msb:0,lsb:0,width:1,fields:['A']}],
  fields:[{name:'A',anchorRef:'ANC'}],links:{rtl:{status:'linked',refs:['x']},ral:{status:'unknown',refs:[]},fw:{status:'unknown',refs:[]},spec:{status:'unknown',refs:[]}},
  values:{mirror:{value:1,known:true},actual:{value:null,known:false}}}}}
test('band is MSB left and unspecified stays unspecified',()=>{
  const c=bandColumns(view.registers.R.band);assert.deepEqual(c.map(x=>x.label),['unspecified','A']);assert.equal(c[0].msb,31)})
test('select keeps mirror and actual apart; unknown stays unknown',()=>{
  const s=selectField(view,'R','A');assert.equal(s.links.ral.status,'unknown');assert.equal(valueText(s.actual,'hex'),'unknown');assert.equal(valueText(s.mirror,'hex'),'0x1')
  assert.equal(selectField(view,'R','nope'),null)})
