import {sourceColumns} from './source-window.mjs'
import {visibleHighlights} from './span-index.js'

// Resolve columns only when this row has a potential painted span.
export function sourcePaintSpans(index,line,text){
  let visible=visibleHighlights(index,line,4096)
  if(!visible.length)return {spans:[],columns:null}
  const columns=sourceColumns(text)
  if(columns.length<4096)visible=visibleHighlights(index,line,columns.length)
  return {spans:visible.map(anchor=>anchor.snapshot.span),columns}
}
