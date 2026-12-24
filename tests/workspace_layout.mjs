import assert from 'node:assert/strict'
import {createLayoutSaver,LAYOUT_SAVE_DEBOUNCE_MS} from '../viewer/state/workspace-layout.mjs'
assert.equal(LAYOUT_SAVE_DEBOUNCE_MS,300)
const store=new Map(), fails=[]
let broken=false
const saver=createLayoutSaver({setItem:(k,v)=>{if(broken)throw new Error('quota');store.set(k,v)}},f=>fails.push(f),20)
saver.schedule('a',1);saver.schedule('a',2)
assert.equal(store.size,0)
await new Promise(r=>setTimeout(r,60))
assert.equal(store.get('a'),'2')
assert.equal(fails.length,0)
broken=true
saver.schedule('a',3);saver.flush()
assert.equal(store.get('a'),'2')
assert.equal(fails.length,1)
assert.equal(fails[0].key,'a')
assert.equal(saver.pendingCount(),0)
console.log('Workspace layout saver: PASS')
