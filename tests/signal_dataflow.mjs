import assert from 'node:assert/strict'
import {overlayPath,enterHierarchy,leaveHierarchy,assignPanes,editorConnection,endpointTraceSelection} from '../viewer/features/waveform/signal-dataflow.mjs'

const diagram={nodes:[{endpoint:'a.x'},{endpoint:'b.y'},{endpoint:'c.z'}],
  edges:[{id:'E1',from:'a.x',to:'b.y'}]}
const before=JSON.stringify(diagram)
const r=overlayPath(diagram,{edges:[
  {dependencyRef:'D1',fromEndpoint:'a.x',toEndpoint:'b.y',kind:'data',certainty:'exact'},
  {dependencyRef:'D2',fromEndpoint:'b.y',toEndpoint:'c.z',kind:'control',certainty:'conservative'},
  {dependencyRef:'D3',fromEndpoint:'b.y',toEndpoint:'q.none',kind:'weird',certainty:'maybe'}]})
assert.deepEqual(r.highlightEdges.map(e=>e.edgeId),['E1'])
assert.equal(r.unsupported.length,2)
assert.equal(r.unsupported[0].reason,'no-diagram-edge')
assert.equal(r.unsupported[1].reason,'endpoint-not-in-diagram')
assert.deepEqual(r.unsupported[1].missing,['q.none'])
assert.equal(r.unsupported[1].certainty,'unknown')
assert.equal(JSON.stringify(diagram),before)
assert.equal(r.cssClass(r.highlightEdges[0]),'signal-path data exact')
assert.deepEqual(overlayPath(null,{edges:[{dependencyRef:'D',fromEndpoint:'a',toEndpoint:'b'}]}).highlightEdges,[])
assert.deepEqual(overlayPath(diagram,null).unsupported,[])
assert.deepEqual(endpointTraceSelection({instanceRef:'u',signalRef:'arr',range:['index',3]}),
  {kind:'unpacked_index',index:3})
const parallel={nodes:diagram.nodes,edges:[...diagram.edges,{id:'E2',from:'a.x',to:'b.y',dependencyRef:'D2'}]}
const ambiguous=overlayPath(parallel,{edges:[{dependencyRef:'D1',fromEndpoint:'a.x',toEndpoint:'b.y'},
  {dependencyRef:'D2',fromEndpoint:'a.x',toEndpoint:'b.y'}]})
assert.equal(ambiguous.unsupported[0].reason,'ambiguous-diagram-edge')
assert.equal(ambiguous.highlightEdges[0].edgeId,'E2')
const sliced={nodes:diagram.nodes,edges:[{id:'slice',from:{instanceRef:'a',signalRef:'x',range:[0,3]},
  to:'b.y',dependencyRef:'D'}]}
const wrongBit=overlayPath(sliced,{edges:[{dependencyRef:'D',
  fromEndpoint:{instanceRef:'a',signalRef:'x',range:[4,7]},toEndpoint:'b.y'}]})
assert.equal(wrongBit.highlightEdges.length,0)
assert.equal(overlayPath(sliced,{edges:[{dependencyRef:'OTHER',
  fromEndpoint:{instanceRef:'a',signalRef:'x',range:[0,3]},toEndpoint:'b.y'}]}).highlightEdges.length,0)
assert.equal(overlayPath(sliced,{edges:[{dependencyRef:'D',
  fromEndpoint:{instanceRef:'a',signalRef:'x',range:[0,3]},toEndpoint:'b.y'}]}).highlightEdges[0].edgeId,'slice')

let s={parentPath:[],current:'top',selection:'sel1'}
s=enterHierarchy(s,'top.u1');s=enterHierarchy(s,'top.u1.u2')
assert.deepEqual(s.parentPath,['top','top.u1'])
assert.equal(s.selection,'sel1')
s=leaveHierarchy(s)
assert.equal(s.current,'top.u1');assert.equal(s.selection,'sel1')
assert.deepEqual(leaveHierarchy({parentPath:[],current:'top',selection:null}).current,'top')

assert.equal(assignPanes('rtl','diagram').ok,true)
assert.equal(assignPanes('spec','rtl').ok,true)
assert.equal(assignPanes('rtl','rtl').ok,false)
assert.equal(assignPanes('diagram','spec').ok,false)
assert.equal(assignPanes('rtl','x').reason,'unknown-pane')
assert.equal(editorConnection().available,false)
console.log('signal_dataflow ok')
