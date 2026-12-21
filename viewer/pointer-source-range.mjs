import {sourceColumnLength} from './source-window.mjs'
import {sourceColumnForTextNode} from './trace-edges.mjs'

// Return a half-open, code-point range in the displayed source row.
// The line-number gutter is excluded from source coordinates.
export function pointerSourceRange(row,x,y){
  const caret=document.caretRangeFromPoint?.(x,y)
  const number=row.firstChild
  if(!number||!caret||!row.contains(caret.startContainer)||number.contains(caret.startContainer))return null
  const indexed=caret.startContainer.nodeType===3&&row.classList.contains('row')?
    sourceColumnForTextNode(row,caret.startContainer,caret.startOffset):null
  let column,length
  if(indexed){({column,length}=indexed)}
  else{
    // Element carets and non-code rows may not have a mapped text node.
    const prefix=document.createRange()
    prefix.setStartAfter(number)
    prefix.setEnd(caret.startContainer,caret.startOffset)
    column=sourceColumnLength(prefix.toString())+1
    length=sourceColumnLength(row.textContent.slice(number.textContent.length))
  }
  const rect=caret.getBoundingClientRect()
  if(rect.height&&x<rect.left&&column>1)column--
  return column<=length?{column,endColumn:column+1}:null
}
