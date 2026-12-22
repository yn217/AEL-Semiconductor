// Opt-in browser probe. The report is synthetic; CLI validation is tested
// independently against the FIFO project in test_decision_catalog.py.
const checks=[]
const find=s=>document.querySelector(s)
const check=(passed,check)=>{checks.push({passed:!!passed,check});if(!passed)throw Error(check)}
async function waitFor(test){
  const end=performance.now()+20000
  while(performance.now()<end){
    const value=test()
    if(value)return value
    await new Promise(resolve=>setTimeout(resolve,50))
  }
  throw Error('UI timeout')
}
let snapshotId=null
try{
  const snapshot=await (await fetch('/api/snapshot')).json()
  snapshotId=snapshot.snapshotId
  const open=await waitFor(()=>find('#interaction-preview-open:not([hidden])'))
  open.click()
  const dialog=await waitFor(()=>find('dialog.interaction-preview[open]'))
  const input=dialog.querySelector('[data-report-file]')
  const report={snapshotId,profileId:snapshot.profileId,inputDigest:'a'.repeat(64),catalogErrors:{},
    cases:[],duplicateCandidates:[],tables:[{id:'DT-FIFO',issues:[],caseCount:'12',approval:'not_reviewed'}],
    tablePage:{tableId:'DT-FIFO',candidateOnly:true,status:'preview',constraintsEvaluated:false,
      total:'12',start:'0',next:null,rows:Array.from({length:12},(_,i)=>({
        id:'DC-'+String(i).padStart(64,'A'),selections:{AX:'P'+i},
        cells:[{outputId:'OUT',specificationState:'needs_review',expectationCandidates:[]}]}))}}
  function upload(){
    const transfer=new DataTransfer()
    transfer.items.add(new File([JSON.stringify({data:report})],'candidate.json',{type:'application/json'}))
    input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}))
  }
  upload()
  const details=await waitFor(()=>dialog.querySelector('[data-report] details'))
  check(details.textContent.includes('候補のみ'),'Candidate page is labelled')
  details.open=true
  await waitFor(()=>details.textContent.includes('AX=P0'))
  check(details.textContent.includes('未承認候補'),'Unapproved status visible')
  const next=[...details.querySelectorAll('button')].find(b=>b.textContent==='次へ')
  next.click()
  check(details.textContent.includes('AX=P10')&&!details.textContent.includes('AX=P0'),'Local page navigation')
  report.snapshotId='old';upload()
  await waitFor(()=>dialog.querySelector('[data-report]')?.textContent.includes('旧版'))
  check(!dialog.querySelector('[data-report] details'),'Stale report rejected')
  dialog.querySelector('[data-close]').click()
}catch(error){checks.push({check:error.message,passed:false})}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({scope:'Structured decision report UI, synthetic report',snapshotId,checks,
    passed:checks.length===4&&checks.every(c=>c.passed),viewport:[innerWidth,innerHeight]})})
