const checks=[]
const find=s=>document.querySelector(s)
async function wait(test,label){
  const end=performance.now()+25000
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
  await wait(()=>find('#spec .source-overview'),'overview')
  const slider=find('#spec .source-overview'), form=slider.form
  const number=form.querySelector('input[type=number]')
  const before=find('#spec [data-source-line]')?.dataset.sourceLine
  const target=Number(slider.max)-100
  slider.value=target
  slider.dispatchEvent(new Event('input',{bubbles:true}))
  check(Number(number.value)===target,'Drag updates line preview')
  await new Promise(r=>setTimeout(r,200))
  check(find('#spec [data-source-line]')?.dataset.sourceLine===before,'Preview preserves source window')
  slider.dispatchEvent(new Event('change',{bubbles:true}))
  await wait(()=>find('#spec [data-source-line="'+target+'"]'),'target line')
  check(Number(find('#spec .source-overview').value)===target,'Committed jump reaches target')
}catch(error){checks.push({check:String(error.message),passed:false})}
let snapshotId=null
try{snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId}catch{}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({scope:'Source overview navigation',checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId})})
