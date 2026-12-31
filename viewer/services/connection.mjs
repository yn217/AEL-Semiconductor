// Guard browser-side mutations while the local Core is unreachable or stale.
// The Core still validates the snapshot and session on every write.
let writable=true
import {createReadCoalescer} from './read-coalescer.mjs'
let permissionRevoked=false, permissionRevision=0, readAccess=new AbortController()
// Local source caches must stop serving content when read access is revoked.
export function readPermissionSignal(){return readAccess.signal}
const reads=createReadCoalescer((input,options={})=>{
  if((options.method||'GET').toUpperCase()!=='GET')return fetch(input,options)
  const signal=options.signal?AbortSignal.any([options.signal,readAccess.signal]):readAccess.signal
  return fetch(input,{...options,signal})
})

// Broadcast only confirmed persistence operations. The notification contains no
// document content, target identifiers, credentials or draft values.
export const changeNoticeKey='sael:work-change:v1'
const persistentRoutes=new Set([
  '/api/v1/manual-requirements','/api/v1/proposals','/api/v1/proposal-batch','/api/v1/reviews',
  '/api/v1/gap-review','/api/v1/gap-drafts','/api/v1/gap-draft-rechecks',
  '/api/v1/interaction-draft','/api/v1/decision-draft','/api/v1/decision-rule-review','/api/v1/decision-case-review',
  '/api/v1/partition-review','/api/v1/partition-drafts',
  '/api/v1/rtl-semantic-review','/api/v1/verification-semantic-review','/api/v1/spec-import','/api/v1/rtl-import','/api/v1/profile-sources',
  '/api/v1/tasks/patterns/save','/api/v1/tasks/checkpoints/save','/api/v1/tasks/requirements/save',
  '/api/v1/spec-review','/api/v1/impact-evidence-review','/api/v1/decision-record-draft','/api/v1/interaction-record-draft'
])
export function isPersistentRequest(input,method,body){
  if(method!=='POST'||typeof input!=='string')return false
  if(input==='/api/v1/spec-review'){
    try{return JSON.parse(body).operation==='write'}catch{return false}
  }
  if(input==='/api/v1/formal-workbench'||input==='/api/v1/run-action'){
    try{
      const op=JSON.parse(body).operation
      const writes=input==='/api/v1/formal-workbench'
        ?['formal-save','formal-approve','formal-run','formal-retry','formal-diagnose','formal-assumption-audit','formal-sensitivity']
        :['initialize','claim','pause','plan-pause','plan-resume','priority-apply','cancel','confirm-cancel','resume',
          'recover','submit','resolve-output','subscription-submit','subscription-release','result-review-commit','plan-close']
      return writes.includes(op)
    }catch{return false}
  }
  if(input==='/api/v1/human-review-action'){
    try{return ['commit','bulk-commit'].includes(JSON.parse(body).operation)}catch{return false}
  }
  if(input==='/api/v1/eda-candidate-import'){
    try{const data=JSON.parse(body);return data.action==='publish'&&data.confirmed===true}catch{return false}
  }
  return persistentRoutes.has(input)
}
export function validChangeNotice(raw){
  try{
    const notice=JSON.parse(raw)
    return notice?.version===1&&typeof notice.nonce==='string'&&notice.nonce.length>0&&notice.nonce.length<=128
  }catch{return false}
}
function announceChange(){
  try{globalThis.localStorage.setItem(changeNoticeKey,JSON.stringify({version:1,
    nonce:globalThis.crypto?.randomUUID?.()||`${Date.now()}-${Math.random()}`}))}catch{}
}

function revokePermission(){
  if(permissionRevoked)return
  permissionRevoked=true;permissionRevision++;writable=false
  readAccess.abort();reads.clear()
  globalThis.dispatchEvent?.(new Event('sael:permission-revoked'))
}

function revokedError(){return new DOMException('認可が失効しました。画面を再読込してください。','AbortError')}

export function statusMode(snapshot,status){
  if(snapshot.instanceId&&status.instanceId!==snapshot.instanceId)return 'restarted'
  if(status.problem)return 'problem'
  return status.snapshotId!==snapshot.snapshotId?'stale':'online'
}

export function setWritable(value){
  if(permissionRevoked)return
  if(writable&&!value)reads.clear()
  writable=Boolean(value)
}

export function request(input,options={}){
  if(permissionRevoked)return Promise.reject(revokedError())
  const method=(options.method||'GET').toUpperCase()
  if(!writable&&['POST','PUT','PATCH','DELETE'].includes(method))
    return Promise.reject(Error('Coreに接続できないか、表示版が古いため保存できません。再接続してください。'))
  const revision=permissionRevision
  return reads.read(input,options).then(response=>{
    if(revision!==permissionRevision)throw revokedError()
    if(response.status===401){revokePermission();throw revokedError()}
    if(response.ok&&isPersistentRequest(input,method,options.body))announceChange()
    return response
  })
}
