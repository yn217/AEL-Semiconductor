// A user navigation supersedes earlier asynchronous catalog opens.
export function workspaceHistoryDirection(event,{canBack=false,canForward=false}={}){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||event.getModifierState?.('AltGraph')||
    !event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return 0
  const target=event.target
  if(target?.isContentEditable||target?.closest?.('input,textarea,select,[contenteditable="true"],[role="textbox"],.monaco-editor,.cm-editor'))return 0
  if(event.key==='ArrowLeft'&&canBack)return -1
  if(event.key==='ArrowRight'&&canForward)return 1
  return 0
}

export function createNavigationIntents(){
  let current=null
  return {
    begin(){
      current?.abort()
      current=new AbortController()
      return current
    },
    cancel(keep=null){
      if(current&&current!==keep){current.abort();current=null}
    },
    reportError(intent,error,report){
      if(intent!==current||intent.signal.aborted||error?.name==='AbortError')return false
      report(error)
      return true
    }
  }
}
