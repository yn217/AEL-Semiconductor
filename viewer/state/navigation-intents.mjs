// A user navigation supersedes earlier asynchronous catalog opens.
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
