import assert from 'node:assert/strict'
import {affectsConnectorRows,visibleConnectorPoints,visibleConnectorXs} from '../viewer/link-overlay.js'

let reads=0
const many=Array.from({length:100000},(_,i)=>({getBoundingClientRect(){
  reads++;return {top:i*10,bottom:i*10+10}
}}))
const visible=visibleConnectorPoints(many,{top:500000,bottom:500200,width:400,height:200})
assert.equal(visible.count,20)
assert.equal(visible.points.length,8)
assert.equal(visible.points[0],500005)
assert.ok(reads<50)
assert.deepEqual(visibleConnectorPoints(many,{top:0,bottom:0,width:0,height:0}),{points:[],count:0})
const columns=Array.from({length:100000},(_,i)=>({getBoundingClientRect:()=>
  ({top:i*10,bottom:i*10+10,left:10,right:210})}))
assert.deepEqual(visibleConnectorXs(columns,{top:500000,bottom:500200,left:0,right:220,width:220,height:200},2),
  {xs:[90,90],count:20})

const element=(matches=false,descendant=false)=>({
  nodeType:1,matches:()=>matches,querySelector:()=>descendant?{}:null
})
const child=(addedNodes=[],removedNodes=[])=>({type:'childList',addedNodes,removedNodes})
assert.equal(affectsConnectorRows(child([{nodeType:3},element()])),false)
assert.equal(affectsConnectorRows(child([element(false,true)])),true)
assert.equal(affectsConnectorRows(child([],[element(true)])),true)
assert.equal(affectsConnectorRows({type:'attributes',attributeName:'class',target:element(),oldValue:'row'}),false)
assert.equal(affectsConnectorRows({type:'attributes',attributeName:'class',target:element(),oldValue:'cp selected-cp'}),true)
assert.equal(affectsConnectorRows({type:'attributes',attributeName:'data-linked'}),true)
assert.equal(affectsConnectorRows({type:'attributes',attributeName:'hidden'}),true)
console.log('Link overlay mutations: PASS')
