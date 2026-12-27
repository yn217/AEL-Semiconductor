import assert from 'node:assert/strict'
import {syncMarkdownCellTabStops} from '../viewer/components/markdown-cell-navigation.mjs'

globalThis.document={activeElement:null}
let writes=0
const row=previousElementSibling=>({previousElementSibling})
const cell=row=>({
  closest:()=>row,
  set tabIndex(value){writes++},
  get tabIndex(){return -1}
})
const first=row(null),second=row(first)
let cells=[cell(first),cell(first),cell(second)]
const handlers={}
const pane={querySelectorAll:()=>cells,addEventListener:(name,fn)=>{handlers[name]=fn}}
syncMarkdownCellTabStops(pane)
const initial=writes
assert.ok(initial>0)
syncMarkdownCellTabStops(pane)
assert.equal(writes,initial,'unchanged rows must not rewrite tab stops')
second.previousElementSibling=null
syncMarkdownCellTabStops(pane)
assert.ok(writes>initial,'changed row grouping must be rebuilt')
assert.ok(handlers.keydown&&handlers.focusin)
console.log('Markdown tab stop reuse: PASS')
