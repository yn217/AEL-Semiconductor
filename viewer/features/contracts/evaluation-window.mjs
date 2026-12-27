// Request and status text for the docs/48 9.1 evaluation window. Core decides fixed/unknown; empty inputs are
// sent as absent so Core reports them as missing instead of filling defaults.
const value=input=>{const text=(input??'').trim();return text===''?undefined:text}
export function evaluationWindowSpec(inputs){
  const includeIncomplete=inputs.includeIncomplete==='true'?true:inputs.includeIncomplete==='false'?false:undefined
  return {
    pvt:{process:value(inputs.process),voltage:value(inputs.voltage),temperature:value(inputs.temperature)},
    clock:{clockRef:value(inputs.clockRef),frequency:value(inputs.frequency)},
    load:value(inputs.load),
    environment:value(inputs.environment),
    measurement:{warmup:value(inputs.warmup),start:value(inputs.start),end:value(inputs.end),includeIncomplete}
  }
}
export function windowStatusLabel(window){
  if(!window)return '評価区間: 未指定'
  return window.fixed?'評価区間: 固定 ('+window.key+')':'評価区間: 未固定 ('+window.missing.join(', ')+')'
}
