import test from 'node:test'
import assert from 'node:assert/strict'
import {linkedTabRanges} from '../viewer/components/artifact-tabs.js'

test('a source jump does not hide the next selection’s noncontiguous links',()=>{
  const first=[{artifact:'rtl-a',id:'a1'}]
  const jump={artifact:'rtl-a',id:'jump'}
  const tab={file:{id:'rtl-a'},highlightSource:first,jumpAnchor:jump,pendingJump:true}
  assert.deepEqual(linkedTabRanges(tab,first),[jump])
  const next=[{artifact:'rtl-a',id:'a2'},{artifact:'rtl-b',id:'b1'},
    {artifact:'rtl-a',id:'a3'},{artifact:'rtl-a',id:'a4'}]
  assert.deepEqual(linkedTabRanges(tab,next).map(r=>r.id),['a2','a3','a4'])
})
