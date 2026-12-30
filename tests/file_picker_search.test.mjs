import test from 'node:test'
import assert from 'node:assert/strict'
import {createFilePickerSearch} from '../viewer/features/spec-rtl/file-picker-search.mjs'

test('file picker cancels stale scans and preserves catalog order',async()=>{
  const files=[{id:'1',path:'rtl/a.sv'},{id:'2',path:'rtl/b.sv'},{id:'3',path:'tb/a.sv'}]
  let resume,blocked=true
  const picker=createFilePickerSearch(files,{chunk:1,yieldTask:()=>blocked?new Promise(resolve=>{resume=resolve}):Promise.resolve()})
  const stale=picker.search('rtl')
  picker.cancel();resume()
  assert.equal(await stale,null)
  blocked=false
  const search=picker.search('a.sv')
  assert.deepEqual(await search,[files[0],files[2]])
  assert.deepEqual(await picker.search('a.sv '),[files[0],files[2]])
  assert.deepEqual(await picker.search(''),files)
})
