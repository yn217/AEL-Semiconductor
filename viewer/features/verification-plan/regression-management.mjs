const EXEC=['queued','running','completed','infra_error','timeout','canceled','not_run']
const SECRET_KEY=/(token|secret|password|passwd|apikey|api_key|credential|auth)/i
const SECRET_ARG=/^(--?[\w-]*(token|secret|password|passwd|api[-_]?key|credential|auth)[\w-]*)(=(.*))?$/i

export const targetKey=a=>[a.testRef,a.profileId,a.seed].map(v=>v==null?'unknown':String(v)).join('|')

export function executionStatus(a){
  return EXEC.includes(a?.executionStatus)?a.executionStatus:'unknown'
}

export function verdict(a){
  const st=executionStatus(a)
  if(st==='unknown')return 'unknown'
  if(st!=='completed')return st
  const cps=a.checkpoints
  if(!Array.isArray(cps)||!cps.length)return 'incomplete'
  if(cps.some(c=>c.status==='fail'))return 'fail'
  if(cps.some(c=>c.status!=='pass'))return 'incomplete'
  return 'pass'
}

export function buildBatchView(batch){
  const rows=new Map()
  for(const a of batch?.attempts||[]){
    const k=targetKey(a)
    if(!rows.has(k))rows.set(k,{key:k,testRef:a.testRef,profileId:a.profileId,seed:a.seed,attempts:[]})
    rows.get(k).attempts.push(a)
  }
  const out=[...rows.values()].map(r=>{
    const attempts=[...r.attempts].sort((x,y)=>String(x.start).localeCompare(String(y.start)))
    const history=attempts.map(a=>({attemptId:a.attemptId,runId:a.runId??null,retryOf:a.retryOf??null,
      executionStatus:executionStatus(a),verdict:verdict(a),start:a.start??null,end:a.end??null}))
    const latest=attempts[attempts.length-1]
    const firstFail=history.find(h=>h.verdict==='fail')||null
    return {...r,attempts,history,latestAttemptId:latest.attemptId,latestVerdict:verdict(latest),firstFailAttemptId:firstFail?.attemptId??null}
  })
  return {batchId:batch?.id??null,rows:out}
}

export function checkpointDetail(attempt){
  const cps=Array.isArray(attempt?.checkpoints)?attempt.checkpoints:null
  return {
    checkpoints:cps?cps.map(c=>({id:c.id,status:c.status??'unknown'})):'unavailable',
    log:attempt?.logRef??'unavailable',
    waveform:attempt?.waveRef??'unavailable'
  }
}

const CONFIG=['rtlHash','specHash','verifHash','snapshotId','compileDigest','runOptionsDigest','toolVersion']

export function compareRuns(latest,baseline){
  if(!latest||!baseline)return {state:'unknown',reason:'run missing',differences:[]}
  if(latest.runId&&latest.runId===baseline.runId)return {state:'same_run',differences:[]}
  if(targetKey(latest)!==targetKey(baseline))return {state:'different_target',differences:['target']}
  const differences=[],unknown=[]
  for(const f of CONFIG){
    if(latest[f]==null||baseline[f]==null){unknown.push(f);continue}
    if(latest[f]!==baseline[f])differences.push(f)
  }
  const state=differences.length?'cross_version':unknown.length?'unknown_config':'same_config'
  return {state,differences,unknown,
    latestVerdict:verdict(latest),baselineVerdict:verdict(baseline),
    notice:state==='cross_version'?'異版比較: '+differences.join(', ')+' が異なる':''}
}

export function preferredBaseline(latest,candidates){
  const sc=(candidates||[]).filter(c=>c.runId!==latest.runId&&targetKey(c)===targetKey(latest))
  return sc.find(c=>compareRuns(latest,c).state==='same_config')||null
}

export function reproCommand(attempt){
  const c=attempt?.command
  if(!c||!Array.isArray(c.argv))return {available:false,reason:'command unavailable'}
  const argv=[];let hide=false
  for(const raw of c.argv){
    const s=String(raw)
    if(hide){argv.push('***');hide=false;continue}
    const m=SECRET_ARG.exec(s)
    if(m){
      if(m[3]!==undefined)argv.push(m[1]+'=***')
      else{argv.push(s);hide=true}
    }else argv.push(s)
  }
  const env={}
  for(const [k,v] of Object.entries(c.env||{}))env[k]=SECRET_KEY.test(k)?'***':String(v)
  return {available:true,argv,env,version:c.version??'unknown',
    text:argv.map(a=>/[\s"']/.test(a)?JSON.stringify(a):a).join(' ')}
}
