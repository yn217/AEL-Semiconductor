import assert from 'node:assert/strict'
import {rightSearchPane,usesRtlFilePicker,sourceSearchShortcut} from '../viewer/features/spec-rtl/source-search-target.mjs'

for(const kind of ['rtl','spec','test'])assert.equal(rightSearchPane(kind),'rtl')
assert.equal(rightSearchPane('sva'),'verification')
assert.equal(rightSearchPane('log'),'verification')
for(const kind of ['pattern','evidence'])assert.equal(rightSearchPane(kind),null)
assert.equal(usesRtlFilePicker('rtl',{artifactKind:'rtl'},'rtl'),true)
assert.equal(usesRtlFilePicker('rtl',{artifactKind:'spec'},'spec'),false)
assert.equal(usesRtlFilePicker('rtl',{artifactKind:'test'},'test'),false)
assert.equal(usesRtlFilePicker('rtl',{artifactKind:'uvm'},'test'),false)
assert.equal(usesRtlFilePicker('rtl',null,'rtl'),true)
assert.equal(usesRtlFilePicker('rtl',null,'test'),false)
assert.equal(usesRtlFilePicker('spec',{artifactKind:'spec'},'rtl'),false)
assert.equal(usesRtlFilePicker('verification',{artifactKind:'sva'},'sva'),false)
const find={key:'f',ctrlKey:true}
assert.equal(sourceSearchShortcut(find),'pane')
assert.equal(sourceSearchShortcut({...find,shiftKey:true}),'global')
assert.equal(sourceSearchShortcut({key:'F',metaKey:true}),'pane')
for(const extra of [{isComposing:true},{keyCode:229},{altKey:true},{repeat:true},{defaultPrevented:true},
  {metaKey:true},{getModifierState:key=>key==='AltGraph'}])assert.equal(sourceSearchShortcut({...find,...extra}),null)
console.log('Source search target checks passed')
