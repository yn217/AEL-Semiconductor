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
  clearTimeout(timer)
  recover('比較ビューを読み込めませんでした。再読み込みしてください。')
  console.error(error)
})
