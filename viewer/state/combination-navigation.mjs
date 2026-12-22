// The two analysis views share navigation while keeping their own filters.
export function setupCombinationNavigation(dialog, active) {
  const nav=document.createElement('nav')
  nav.setAttribute('aria-label','組合せ検証')
  const entries=[['decision','条件組合せ','decision-preview-open'],
    ['interaction','動作組合せ・時系列','interaction-preview-open']]
  for(const [kind,label,id] of entries){
    const target=document.getElementById(id)
    if(!target||target.hidden)continue
    const button=document.createElement('button')
    button.type='button'
    button.textContent=label
    button.setAttribute('aria-current',kind===active?'page':'false')
    button.disabled=kind===active
    button.onclick=()=>{
      target.dataset.resumeCombination='1'
      dialog.close()
      target.click()
    }
    nav.append(button)
  }
  dialog.querySelector('header').after(nav)
}

export function takeCombinationResume(button){
  const resume=button.dataset.resumeCombination==='1'
  delete button.dataset.resumeCombination
  return resume
}
