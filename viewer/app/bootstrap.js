// Keep the existing command elements and their handlers; these disclosures only arrange them.
const menus = [...document.querySelectorAll('[data-command-menu]')]
const overflow = document.getElementById('work-overflow')
const narrow = matchMedia('(max-width: 1439px)')
function dismiss(menu, restoreFocus = false) {
  if (menu === overflow && !narrow.matches) return
  menu.open = false
  if (restoreFocus) menu.querySelector('summary').focus()
}
function sizeOverflow() {
  const hadFocus = overflow.contains(document.activeElement)
  const summary = overflow.querySelector('summary')
  // Keep an in-use command reachable when crossing the responsive boundary.
  const focusedCommand = hadFocus && document.activeElement !== summary
  overflow.open = !narrow.matches || focusedCommand
  if (!narrow.matches && hadFocus && document.activeElement === summary) {
    (overflow.querySelector('button:not([hidden]):not(:disabled)') ||
      document.getElementById('swap')).focus()
  }
}
sizeOverflow()
narrow.addEventListener('change', sizeOverflow)

document.addEventListener('click', event => {
  const target = event.target
  if (!(target instanceof Element)) return
  // Pane commands are a persistent set of controls within the disclosure.
  if (target.closest('[data-keep-command-open]')) return
  const active = target.closest('[data-command-menu]')
  for (const menu of menus) if (menu !== active) dismiss(menu)
  const button = target.closest('button')
  if (button && active?.open && !button.disabled) {
    if (active === overflow && !narrow.matches) return
    const commandFocus = document.activeElement
    const dialog = commandFocus?.closest('dialog[open]')
    if (dialog && !active.contains(dialog)) {
      // Native dialog restoration targets the original button, now inside a
      // closed disclosure. Return to its visible summary, not the document.
      dialog.addEventListener('close', () => {
        const focus = document.activeElement
        const anotherModal = [...document.querySelectorAll('dialog[open]')]
          .some(open => open !== dialog && open.matches(':modal'))
        if (!anotherModal && !active.open && active.isConnected &&
            (focus === document.body || active.contains(focus) || dialog.contains(focus))) {
          active.querySelector('summary').focus({preventScroll:true})
        }
      }, {once:true})
    }
    // Leave a dialog or a deliberate destination focused while it is open.
    dismiss(active, active.contains(commandFocus))
  }
})
document.addEventListener('keydown', event => {
  if (event.key !== 'Escape' || event.defaultPrevented) return
  const current = document.activeElement?.closest('[data-command-menu][open]')
  if (!current || (current === overflow && !narrow.matches)) return
  event.preventDefault()
  dismiss(current, true)
})
import('../state/workspace-layout-dom.mjs').then(module => module.installWorkspaceLayout()).catch(console.error)
// Keep a recovery path available even if the application module graph stalls.
// Comparison panes and history are restored by the workbench.
if('scrollRestoration' in history)history.scrollRestoration='manual'
let ready=false
let warning=false
const notice=document.getElementById('notice')
const retry=document.getElementById('fresh')
function recover(message){
  warning=true
  if(!notice.textContent)notice.textContent=message
  retry.hidden=false
  retry.textContent='ビューを再読み込み'
  retry.onclick=()=>location.reload()
}
const timer=setTimeout(()=>recover('ビューの読み込みに時間がかかっています。再読み込みできます。'),30000)
// Overlap catalog initialization with loading the application modules.
// The application adopts this worker after installing its own listeners.
try{
  const worker=new Worker('/workers/graph.js',{type:'module'}), messages=[]
  const receive=event=>messages.push(event)
  const fail=()=>{window.__saelCatalogStartup.failed=true}
  window.__saelCatalogStartup={worker,messages,failed:false,detach(){
    worker.removeEventListener('message',receive)
    worker.removeEventListener('error',fail)
  }}
  worker.addEventListener('message',receive)
  worker.addEventListener('error',fail)
  worker.postMessage('build')
}catch{}
window.addEventListener('sael:modules-ready',()=>{
  ready=true
  clearTimeout(timer)
  if(warning){
    notice.textContent=''
    retry.hidden=true
    retry.onclick=null
  }
},{once:true})
import('./app.js').catch(error=>{
  window.__saelCatalogStartup?.worker.terminate()
  delete window.__saelCatalogStartup
  clearTimeout(timer)
  recover('比較ビューを読み込めませんでした。再読み込みしてください。')
  console.error(error)
})
