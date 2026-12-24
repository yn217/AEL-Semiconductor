import assert from 'node:assert/strict'
import {rightSearchPane,usesRtlFilePicker} from '../viewer/features/spec-rtl/source-search-target.mjs'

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
console.log('Source search target checks passed')
