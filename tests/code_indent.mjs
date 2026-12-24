import assert from 'node:assert/strict'
import {codeIndentGuides} from '../viewer/rendering/code-indent.mjs'

for(const [text,width] of [['',0],['  assign',0],['    assign',4],['\t  x',4],['  \tx',4],
  ['\t\tx',8],[' '.repeat(100000)+'x',80],['x    ',0]]){
  assert.equal(codeIndentGuides(text),width)
}
console.log('Code indentation guides: PASS')
