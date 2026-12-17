import assert from 'node:assert/strict'
import {compareConnectorGeometry,connectorRows} from '../viewer/link-overlay.js'
const box=(left,top,right,bottom)=>({left,top,right,bottom})
const panel=box(100,10,400,200),code=box(110,90,390,180)
assert.deepEqual(compareConnectorGeometry(panel,code,box(120,40,150,60),box(110,100,380,120),300),
  [120,50,110,110,104])
assert.equal(compareConnectorGeometry(panel,code,box(120,201,150,220),box(110,100,380,120),300),null)
assert.equal(compareConnectorGeometry(panel,code,box(120,40,150,60),box(110,181,380,190),300),null)
assert.equal(compareConnectorGeometry(panel,code,box(420,40,450,60),box(110,100,380,120),300),null)
assert.deepEqual(compareConnectorGeometry(panel,code,box(120,0,150,20),box(110,170,380,190),175),
  [120,15,110,172.5,104])
console.log('Compare connector geometry: PASS')

const checkpoint={closest:()=>null,matches:()=>false}
const card={closest:()=>null,matches:()=>true,querySelector:()=>checkpoint}
const standalone={closest:()=>null,matches:()=>true,querySelector:()=>null}
assert.deepEqual(connectorRows({querySelectorAll:()=>[card,checkpoint,standalone]}),
  [checkpoint,standalone])
console.log('Connector row selection: PASS')
