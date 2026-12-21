import assert from 'node:assert/strict'
import {sourceLocation} from '../viewer/source-location.mjs'

const rect=(top,bottom)=>({top,bottom})
let row={classList:{contains:()=>false},getClientRects:()=>[1],getBoundingClientRect:()=>rect(30,50)}
const pane={getClientRects:()=>[1],querySelector:()=>row,getBoundingClientRect:()=>rect(10,100),
  firstElementChild:{classList:{contains:()=>false}}}
const view={art:'RTL',first:20,rows:Array(30)}
const anchor=line=>({artifact:'RTL',snapshot:{span:{startLine:line}}})
assert.equal(sourceLocation(pane,view,anchor(25)),'visible')
row.getBoundingClientRect=()=>rect(-20,5)
assert.equal(sourceLocation(pane,view,anchor(25)),'above')
row.getBoundingClientRect=()=>rect(110,130)
assert.equal(sourceLocation(pane,view,anchor(25)),'below')
row.classList.contains=()=>true
assert.equal(sourceLocation(pane,view,anchor(25)),'folded')
row=null
assert.equal(sourceLocation(pane,view,anchor(10)),'above')
assert.equal(sourceLocation(pane,view,anchor(50)),'below')
assert.equal(sourceLocation(pane,view,anchor(25)),null,'a rendered document may omit source lines')
assert.equal(sourceLocation(pane,view,{...anchor(25),artifact:'OTHER'}),null)
console.log('Source location: PASS')
