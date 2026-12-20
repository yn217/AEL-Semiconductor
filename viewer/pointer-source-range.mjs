import {sourceColumnLength} from './source-window.mjs'

// Return a half-open, code-point range in the displayed source row.
// The line-number gutter is excluded from source coordinates.
export function pointerSourceRange(row,x,y){
  const caret=document.caretRangeFromPoint?.(x,y)
  const number=row.firstChild
  if(!number||!caret||!row.contains(caret.startContainer)||number.contains(caret.startContainer))return null
  const prefix=document.createRange()
  prefix.setStartAfter(number)
  prefix.setEnd(caret.startContainer,caret.startOffset)
  let column=sourceColumnLength(prefix.toString())+1
  const rect=caret.getBoundingClientRect()
  if(rect.height&&x<rect.left&&column>1)column--
  const length=sourceColumnLength(row.textContent.slice(number.textContent.length))
  return column<=length?{column,endColumn:column+1}:null
}
