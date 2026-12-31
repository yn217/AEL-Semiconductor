import assert from 'node:assert/strict'
import {comparisonModel,comparisonShortcut,buildComparisonContext,warningPageModel} from '../viewer/features/workflow/comparison-focus.mjs'

const model=comparisonModel({pairs:[{id:'a'},{id:'b'},{id:'b'}],
  warnings:[{severity:'info',message:'later'},{severity:'critical',message:'first'}],
  axes:{executionState:'not_run',result:'pass',evidenceFreshness:'stale'}})
assert.deepEqual(model.pairs.map(p=>p.id),['a'])
assert.equal(model.warnings[0].message,'first')
assert.ok(model.warnings.some(w=>w.message.includes('重複')))
assert.ok(model.axes.find(a=>a.axis==='result').invalid)
const key={ctrlKey:true,altKey:true,key:'ArrowDown'}
assert.equal(comparisonShortcut(key),1)
assert.equal(comparisonShortcut({...key,target:{tagName:'TEXTAREA'}}),0)
assert.equal(comparisonShortcut({...key,isComposing:true}),0)
assert.equal(comparisonShortcut({...key,keyCode:229}),0)
assert.equal(comparisonShortcut({...key,getModifierState:name=>name==='AltGraph'}),0)
assert.equal(comparisonShortcut({...key,defaultPrevented:true}),0)
const trace={id:'T',from:{id:'REQ-1'},relation:'implemented_by',scope:['p'],
  reviewState:'proposed',anchors:[{anchorId:'A'}]}
const context={requirementId:'REQ-1',profileId:'p',specAnchors:[{id:'S'}],
  traces:[trace],resolve:id=>({id})}
assert.equal(buildComparisonContext(context).pairs.length,1)
assert.equal(buildComparisonContext(context).warnings[0].severity,'warning')
assert.equal(buildComparisonContext({...context,profileId:'other'}).pairs.length,0)
assert.equal(buildComparisonContext({...context,specAnchors:[{id:'S'},{id:'S2'}]}).pairs.length,0)
const denseWarnings=[{rank:0,message:'critical'},...Array.from({length:65},(_,i)=>({rank:2,message:String(i)}))]
const warningPage=warningPageModel(denseWarnings,2)
assert.equal(warningPage.pinned,denseWarnings[0])
assert.equal(warningPage.importantCount,1)
assert.equal(warningPage.items.length,5)
assert.equal(warningPage.pages,3)
