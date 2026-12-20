import assert from 'node:assert/strict'
import {affectsConnectorRows} from '../viewer/link-overlay.js'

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
