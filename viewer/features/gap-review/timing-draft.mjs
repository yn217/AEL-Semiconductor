export function timingDraft({origin,clock,delay,unit,phase}){
  const fields=[origin,clock,delay,unit,phase].map(v=>String(v??'').trim())
  const [event,domain,amount,scale,sample]=fields
  if(!event||!domain||fields.some(v=>/[\r\n·]/.test(v))||!/^\d{1,12}(?:\.\d{1,6})?$/.test(amount)||
    !['cycle','ns','ps'].includes(scale)||!['pre','sample','post','未確定'].includes(sample)||
    scale==='cycle'&&amount.includes('.'))throw Error('起点、クロック、遅延、単位、観測位相を確認してください。')
  return `起点=${event} · clock=${domain} · delay=${amount} ${scale} · phase=${sample}`
}

export function parseTimingDraft(text){
  const match=/^起点=([^·]+) · clock=([^·]+) · delay=(\d+(?:\.\d+)?) (cycle|ns|ps) · phase=(pre|sample|post|未確定)$/.exec(text)
  if(!match)return null
  const [,origin,clock,delay,unit,phase]=match
  try{const value={origin,clock,delay,unit,phase};timingDraft(value);return value}catch{return null}
}
