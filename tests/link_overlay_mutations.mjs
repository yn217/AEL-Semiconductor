import assert from 'node:assert/strict'
import {affectsConnectorRows,sourceRowsChanged} from '../viewer/link-overlay.js'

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
assert.equal(sourceRowsChanged(child([element(false,true)])),true)
assert.equal(sourceRowsChanged(child([],[element(true)])),true)
assert.equal(sourceRowsChanged(child([{nodeType:3},element()])),false)
assert.equal(sourceRowsChanged({type:'attributes',attributeName:'data-source-artifact'}),true)
const folded={matches:()=>true,classList:{contains:()=>true}}
assert.equal(sourceRowsChanged({type:'attributes',attributeName:'class',target:folded,oldValue:'row'}),true)
assert.equal(sourceRowsChanged({type:'attributes',attributeName:'class',target:folded,oldValue:'row sv-fold-hidden'}),false)
console.log('Link overlay mutations: PASS')
