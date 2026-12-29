import assert from 'node:assert/strict'
import {captureMappedState,restoreMappedState} from '../viewer/features/spec-rtl/source-window.mjs'
import {mappedFocusIndex,mappedRows,mappedRowIndex,invalidateMappedRows,syncMappedTabStop,sourcePageForViewport,sourceWindowFirst,sourceWindowStep,sourceWindowKey,createSelectionLookup} from '../viewer/features/spec-rtl/source-window.mjs'
assert.equal(sourcePageForViewport(256,720),56)
assert.equal(sourcePageForViewport(256,1080),59)
assert.equal(sourcePageForViewport(256,2160),107)
assert.equal(sourcePageForViewport(512,4320),210)
assert.equal(sourcePageForViewport(48,1080),48)
const lookup=createSelectionLookup(), old=lookup.begin(), latest=lookup.begin()
assert.equal(old.aborted,true)
assert.equal(lookup.isCurrent(old),false)
assert.equal(lookup.isCurrent(latest),true)
lookup.cancel()
assert.equal(latest.aborted,true)
assert.equal(lookup.isCurrent(latest),false)
const applied=[]
let finishFirst,finishSecond
async function selectAfter(promise){
  const signal=lookup.begin(), value=await promise
  if(lookup.isCurrent(signal))applied.push(value)
}
const first=selectAfter(new Promise(resolve=>finishFirst=resolve))
const second=selectAfter(new Promise(resolve=>finishSecond=resolve))
finishSecond('new');await second
finishFirst('old');await first
assert.deepEqual(applied,['new'])
const anchor={id:'A',snapshot:{span:{startLine:1,startColumn:2,endLine:1,endColumn:4}}}
assert.equal(sourceWindowKey('F','hash',1,[anchor],true,null,null),
  sourceWindowKey('F','hash',1,[structuredClone(anchor)],true,null,null))
assert.notEqual(sourceWindowKey('F','hash',1,[anchor],true,null,null),
  sourceWindowKey('F','new',1,[anchor],true,null,null))
assert.equal(sourceWindowKey('F','hash',1,[anchor],true,{packed:true},null),null)
assert.equal(sourceWindowKey('F','hash',1,[anchor],true,null,true),null)
for(const lines of [1,127,128,129,1000000]){
  for(const target of [1,Math.ceil(lines/2),lines]){
    const first=sourceWindowFirst(target,lines,128)
    assert.ok(first>=1&&first<=target&&target<first+128)
  }
}
assert.ok(sourceWindowStep(128)<128)
assert.equal(mappedFocusIndex(0,3,'ArrowUp'),0)
assert.equal(mappedFocusIndex(1,3,'ArrowDown'),2)
assert.equal(mappedFocusIndex(2,3,'ArrowDown'),2)
assert.equal(mappedFocusIndex(1,3,'Home'),0)
assert.equal(mappedFocusIndex(1,3,'End'),2)
assert.equal(mappedFocusIndex(0,0,'End'),-1)
assert.equal(mappedFocusIndex(0,3,'Enter'),-1)
const rows=[1,2,3].map(n=>({dataset:{line:String(n)},tabIndex:-1}))
globalThis.document={activeElement:null}
const pane={querySelectorAll:()=>rows}
syncMappedTabStop(pane,'2')
assert.deepEqual(rows.map(r=>r.tabIndex),[-1,0,-1])
document.activeElement=rows[2]
syncMappedTabStop(pane,'1')
assert.deepEqual(rows.map(r=>r.tabIndex),[-1,-1,0])
let scans=0
const cachedPane={contains:row=>rows.includes(row),querySelectorAll:()=>{scans++;return rows}}
document.activeElement=null
syncMappedTabStop(cachedPane)
syncMappedTabStop(cachedPane)
assert.equal(scans,1)
assert.equal(mappedRows(cachedPane),mappedRows(cachedPane))
for(let i=0;i<1000;i++)assert.equal(mappedRowIndex(cachedPane,rows[i%3]),i%3)
assert.equal(mappedRowIndex(cachedPane,{}),-1)
invalidateMappedRows(cachedPane)
mappedRows(cachedPane)
assert.equal(scans,2)
cachedPane.firstElementChild={}
mappedRows(cachedPane)
assert.equal(scans,3)
rows[0].matches=()=>true
document.activeElement=rows[0]
syncMappedTabStop(cachedPane)
assert.deepEqual(rows.map(r=>r.tabIndex),[0,-1,-1])
assert.equal(scans,3)

// Reattach a cached window without scanning its unchanged rows again.
const originalRoot={}, otherRoot={}, otherRows=[{dataset:{line:'9'},tabIndex:-1}]
let currentRows=rows, windowScans=0
const reattached={firstElementChild:originalRoot,childElementCount:4,
  contains:r=>currentRows.includes(r),querySelectorAll:()=>{windowScans++;return currentRows}}
document.activeElement=null
syncMappedTabStop(reattached)
const state=captureMappedState(reattached)
currentRows=otherRows;reattached.firstElementChild=otherRoot;reattached.childElementCount=2
invalidateMappedRows(reattached);syncMappedTabStop(reattached)
assert.equal(restoreMappedState(reattached,state),false)
currentRows=rows;reattached.firstElementChild=originalRoot;reattached.childElementCount=4
assert.equal(restoreMappedState(reattached,state),true)
syncMappedTabStop(reattached)
assert.equal(windowScans,2)
assert.equal(mappedRowIndex(reattached,rows[2]),2)
reattached.childElementCount=3
assert.equal(restoreMappedState(reattached,state),false)
