import assert from 'node:assert/strict'
import {codeToolbarModel,sourceLocationBarModel,stepAnchor,traceGutterModel,symbolPopupModel,focusRange} from '../viewer/features/spec-rtl/rtl-viewer.mjs'

for(const kind of ['RTL','UVM','SVA'])assert.equal(codeToolbarModel({kind,level:'L1'}).kind,kind)
let t=codeToolbarModel({kind:'RTL',file:'a.sv',version:'v1',profile:'p',scope:'top',level:'L1',state:'ready'})
assert.equal(t.instanceValuesAllowed,false)
assert.equal(codeToolbarModel({level:'L3'}).instanceValuesAllowed,true)
t=codeToolbarModel({kind:'VHDL',level:'L9',state:'x'})
assert.deepEqual([t.kind,t.level,t.profile,t.version,t.state],[null,null,null,null,'unknown'])

const anchors=[{id:'a'},{id:'b'},{id:'c'}]
assert.equal(sourceLocationBarModel({line:3,column:5},anchors,'b').label,'3:5 / 2/3')
assert.equal(sourceLocationBarModel({line:0,column:1},anchors,'zz').label,'?:? / -/3')
assert.equal(sourceLocationBarModel(null).line,null)
assert.equal(stepAnchor(anchors,'a',1),'b')
assert.equal(stepAnchor(anchors,'a',-1),'c')
assert.equal(stepAnchor(anchors,null,1),'a')
assert.equal(stepAnchor([],'a',1),null)
assert.equal(stepAnchor(anchors,'a',2),null)

const g=[{id:'1',startLine:2,endLine:4,state:'ok',role:'req'},{id:'2',startLine:4,state:'bad',role:'test'}]
assert.deepEqual(traceGutterModel(g,3),{line:3,count:1,state:'ok',roles:['req'],ids:['1']})
assert.equal(traceGutterModel(g,4).state,'mixed')
assert.equal(traceGutterModel(g,9).state,null)
assert.equal(traceGutterModel([{id:'x',startLine:1}],1).state,'unknown')

assert.equal(symbolPopupModel(null).status,'unresolved')
assert.equal(symbolPopupModel({name:'x'}).reason,'no-definition')
const d={qualifiedName:'top.u.x',instancePath:'top/u',span:{startLine:1}}
assert.equal(symbolPopupModel({name:'x',definitions:[d]},{level:'L1'}).instancePath,null)
assert.equal(symbolPopupModel({name:'x',definitions:[d]},{level:'L3'}).instancePath,'top/u')
assert.equal(symbolPopupModel({name:'x',definitions:[d,{...d,qualifiedName:'top.v.x'}]}).status,'ambiguous')

assert.equal(focusRange('a.sv',{startLine:2,endLine:5},10).editable,false)
assert.equal(focusRange('a.sv',{startLine:2,endLine:5},10).startLine,2)
for(const s of [{startLine:5,endLine:2},{startLine:0,endLine:1},{startLine:1,endLine:11},null])
  assert.equal(focusRange('a.sv',s,10).diagnostic,'invalid-range')
console.log('rtl_viewer ok')
