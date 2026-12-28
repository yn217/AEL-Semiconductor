import assert from 'node:assert/strict'
import {affectsConnectorRows,sourceRowsChanged,traceFrameKey,affectsTraceScroll} from '../viewer/rendering/link-overlay.js'
globalThis.document={};globalThis.window={}
{
  const child={contains:()=>false},workspace={contains:node=>node===child},panel={contains:()=>false}
  const ancestor={contains:node=>node===workspace}
  assert.equal(affectsTraceScroll(child,workspace,panel),true)
  assert.equal(affectsTraceScroll(ancestor,workspace,panel),true)
  assert.equal(affectsTraceScroll({contains:()=>false},workspace,panel),false)
  assert.equal(affectsTraceScroll(document,workspace,panel),true)
}

const rect={left:0,top:0,width:200,height:100}
const pane={scrollLeft:0,scrollTop:0,scrollWidth:200,scrollHeight:500}
const key=traceFrameKey(1,false,800,[rect,rect],[pane,pane])
assert.equal(traceFrameKey(1,false,800,[{...rect},rect],[pane,{...pane}]),key)
assert.notEqual(traceFrameKey(2,false,800,[rect,rect],[pane,pane]),key)
assert.notEqual(traceFrameKey(1,false,800,[rect,rect],[pane,{...pane,scrollTop:1}]),key)
assert.notEqual(traceFrameKey(1,true,800,[rect,rect],[pane,pane]),key)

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
