import assert from 'node:assert/strict'
import {paneFocusShortcut,focusSourcePane} from '../viewer/features/spec-rtl/source-window.mjs'

const key={ctrlKey:true,altKey:true,code:'Digit1'}
assert.equal(paneFocusShortcut(key),'spec')
assert.equal(paneFocusShortcut({...key,code:'Digit2'}),'right')
assert.equal(paneFocusShortcut({...key,code:'Digit4'},{spec:null,right:'Ctrl+Alt+4'}),'right')
assert.equal(paneFocusShortcut(key,{spec:null,right:null}),null)
for(const extra of [{altKey:false},{ctrlKey:false},{shiftKey:true},{isComposing:true},
  {metaKey:true},{getModifierState:()=>true},{code:'Digit3'}])
  assert.equal(paneFocusShortcut({...key,...extra}),null)
let focused=''
const selected={focus:()=>{focused='selected'}}
const stop={focus:()=>{focused='stop'}}
const pane={tabIndex:-1,querySelector:s=>s.includes('.selected')?selected:stop,
  focus:()=>{focused='pane'}}
assert.equal(focusSourcePane(pane),true)
assert.equal(focused,'selected')
pane.querySelector=s=>s.includes('.selected')?null:stop
focusSourcePane(pane);assert.equal(focused,'stop')
pane.querySelector=()=>null
focusSourcePane(pane);assert.equal(focused,'pane');assert.equal(pane.tabIndex,0)
assert.equal(focusSourcePane(null),false)
console.log('Pane focus: PASS')
