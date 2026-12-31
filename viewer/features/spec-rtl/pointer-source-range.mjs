import {sourceColumnLength} from './source-window.mjs'
import {sourceColumnForTextNode} from '../../rendering/trace-edges.mjs'

// Keep the source the user selected in place when navigating to a linked
// requirement, but never preserve a pane that has since switched artifacts.
export function selectionPaneToPreserve(range,view){
  return range&&['spec','rtl','verification'].includes(range.pane)&&view?.art===range.art?range.pane:null
}

// Resolve a DOM selection endpoint to the original Unicode source position.
export function sourceSelectionPoint(node,offset,bias='start'){
  // DOM offsets use UTF-16. A boundary inside a surrogate pair cannot name
  // a source column, so do not silently move it to a neighboring character.
  if(node?.nodeType===3){
    const text=node.data
    if(!Number.isSafeInteger(offset)||offset<0||offset>text.length||
      (offset>0&&offset<text.length&&/[\uD800-\uDBFF]/.test(text[offset-1])&&/[\uDC00-\uDFFF]/.test(text[offset])))return null
  }
  const element=node?.nodeType===1?node:node?.parentElement
  const row=element?.closest('.row,.raw')
  if(!row||row.firstChild?.contains(node))return null
  const number=row.querySelector('.num')
  if(!number)return null
  const line=Number(row.dataset.sourceLine||number.textContent)
  if(!Number.isSafeInteger(line)||line<1)return null
  const mapped=element.closest('[data-source-start]')
  if(node.nodeType===3&&(row.classList.contains('row')||mapped)){
    const position=sourceColumnForTextNode(row,node,offset)
    if(position)return {row,line,column:position.column}
  }
  const prefix=document.createRange()
  if(mapped&&row.contains(mapped)){
    prefix.selectNodeContents(mapped);prefix.setEnd(node,offset)
    return {row,line,column:Number(mapped.dataset.sourceStart)+sourceColumnLength(prefix.toString())+1}
  }
  if(row.classList.contains('md-rendered')){
    // Browser ranges may end on an element boundary (for example after a
    // <strong> or table cell). Rendered text omits Markdown delimiters, so
    // resolve the nearest mapped source span instead of counting row text.
    if(node.nodeType!==1)return null
    function edge(direction){
      let parent=node, index=offset+(direction<0?-1:0)
      while(parent&&row.contains(parent)){
        const children=parent.childNodes
        for(;index>=0&&index<children.length;index+=direction){
          const child=children[index]
          if(child.nodeType!==1||child.closest('.md-syntax,.num,[aria-hidden="true"]'))continue
          const spans=child.matches('[data-source-start]')?[child]:[...child.querySelectorAll('[data-source-start]')]
          const visible=spans.filter(span=>!span.closest('.md-syntax,.num,[aria-hidden="true"]'))
          const span=direction>0?visible[0]:visible.at(-1)
          if(span){
            const start=Number(span.dataset.sourceStart)
            if(Number.isSafeInteger(start))return start+(direction<0?sourceColumnLength(span.textContent):0)+1
          }
        }
        if(parent===row)break
        const child=parent;parent=parent.parentElement
        if(!parent)break
        index=Array.prototype.indexOf.call(parent.childNodes,child)+direction
      }
      return null
    }
    const direction=bias==='end'?-1:1
    const column=edge(direction)??edge(-direction)
    return column===null?null:{row,line,column}
  }
  prefix.setStartAfter(row.firstChild);prefix.setEnd(node,offset)
  return {row,line,column:sourceColumnLength(prefix.toString())+1}
}

// Return a half-open, code-point range in the displayed source row.
// The line-number gutter is excluded from source coordinates.
export function pointerSourceRange(row,x,y){
  const caret=document.caretRangeFromPoint?.(x,y)
  const number=row.firstChild
  if(!number||!caret||!row.contains(caret.startContainer)||number.contains(caret.startContainer))return null
  if(row.classList.contains('md-rendered')){
    // Markdown hides delimiters and may contain controls with generated text.
    // Each rendered source span carries its original code-point offset.
    const node=caret.startContainer
    const span=(node.nodeType===3?node.parentElement:node)?.closest?.('[data-source-start]')
    if(!span||!row.contains(span)||!span.contains(node))return null
    const prefix=document.createRange()
    prefix.selectNodeContents(span)
    prefix.setEnd(node,caret.startOffset)
    const start=Number(span.dataset.sourceStart)
    const length=sourceColumnLength(span.textContent)
    let offset=sourceColumnLength(prefix.toString())
    const rect=caret.getBoundingClientRect()
    if(rect.height&&x<rect.left&&offset>0)offset--
    return Number.isSafeInteger(start)&&offset<length?{column:start+offset+1,endColumn:start+offset+2}:null
  }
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
