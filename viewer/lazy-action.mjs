// Defer optional dialogs until requested. Replay one click after setup has
// installed the dialog's normal handler, including keyboard-generated clicks.
export function bindLazyButton(button,initialize,onError=()=>{}){
  let pending=null
  const firstClick=event=>{
    event.preventDefault()
    event.stopImmediatePropagation()
    if(pending)return
    button.setAttribute('aria-busy','true')
    pending=Promise.resolve().then(initialize).then(()=>{
      button.removeEventListener('click',firstClick,{capture:true})
      button.removeAttribute('aria-busy')
      button.click()
    }).catch(error=>{
      pending=null
      button.removeAttribute('aria-busy')
      onError(error)
    })
  }
  button.addEventListener('click',firstClick,{capture:true})
}
