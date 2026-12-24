import assert from 'node:assert/strict'
import {pointerSourceRange} from '../viewer/features/spec-rtl/pointer-source-range.mjs'

const text='a😀b'
const span={dataset:{sourceStart:'7'},textContent:text,contains:()=>true}
const node={nodeType:3,parentElement:{closest:()=>span}}
const number={contains:()=>false}
const row={firstChild:number,contains:()=>true,classList:{contains:name=>name==='md-rendered'}}
let offset=0
globalThis.document={
  caretRangeFromPoint:()=>({startContainer:node,startOffset:offset,
    getBoundingClientRect:()=>({height:10,left:20})}),
  createRange:()=>({
    selectNodeContents(){},
    setEnd(_node,end){this.end=end},
    toString(){return text.slice(0,this.end)}
  })
}
try{
  for(const [utf16,column] of [[0,8],[1,9],[3,10]]){
    offset=utf16
    assert.deepEqual(pointerSourceRange(row,21,0),{column,endColumn:column+1})
  }
  offset=3
  assert.deepEqual(pointerSourceRange(row,19,0),{column:9,endColumn:10})
  node.parentElement.closest=()=>null
  assert.equal(pointerSourceRange(row,21,0),null)
}finally{delete globalThis.document}
