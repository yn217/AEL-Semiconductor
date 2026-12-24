const checks=[]
const find=s=>document.querySelector(s)
async function wait(test,label){
  const end=performance.now()+20000
  while(performance.now()<end){
    if(test())return
    await new Promise(r=>setTimeout(r,50))
  }
  throw Error('Timeout: '+label)
}
function check(value,label){
  checks.push({check:label,passed:!!value})
  if(!value)throw Error(label)
}
try{
  await wait(()=>find('#interaction-preview-open')&&!find('#interaction-preview-open').hidden,'open')
  find('#interaction-preview-open').click()
  const root='dialog.interaction-preview[open] '
  await wait(()=>find(root+'[data-multi-search]'),'dialog')
  find(root+'[data-multi-search]').click()
  await wait(()=>find(root+'[data-cases] h3'),'cases')
  check(!!find(root+'[data-cases] button'),'Multi-operation cases available')
  find(root+'[data-multi-ops]').value='READ,WRITE'
  find(root+'[data-multi-search]').click()
  await wait(()=>find(root+'[data-cases] h3'),'filtered cases')
  const buttons=[...document.querySelectorAll(root+'[data-cases] button')].filter(n=>n.textContent.includes('動作 ·'))
  check(buttons.length>0&&buttons.every(n=>n.textContent.includes('READ')&&n.textContent.includes('WRITE')),'Operation intersection filter')
  buttons[0].click()
  await wait(()=>find(root+'[data-timeline] h3'),'timeline')
  check(true,'Case timeline opens')
}catch(error){checks.push({check:String(error.message),passed:false})}
let snapshotId=null
try{snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId}catch{}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({scope:'Multi-operation interaction filter',checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId})})
