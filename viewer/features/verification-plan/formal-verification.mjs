// View model for docs/60 §9.3: formal counterexample, assumptions, property and result side by side.
// Formal (solver) steps and simulated waveform samples are kept in separate lanes and never merged.
export function formalLane(result){
  const cx=result&&result.counterexample
  if(!cx)return {origin:'formal',available:false,steps:[],unknown:['counterexample']}
  return {origin:'formal',available:true,label:'formal counterexample (not simulation)',
    steps:cx.steps.map(s=>({step:s.step,domain:s.domain==null?'unknown':s.domain,
      signals:s.signals.map(g=>({symbol:g.symbol,value:g.value==null?'unknown':String(g.value)}))})),
    initialState:cx.initialState==null?'unknown':cx.initialState,
    assumptionRefs:cx.assumptionRefs||[],violatedProperty:cx.violatedProperty==null?'unknown':cx.violatedProperty,
    unknown:cx.unknown||[]}
}
export function simLane(samples){
  return {origin:'simulation',available:Array.isArray(samples)&&samples.length>0,samples:Array.isArray(samples)?samples:[]}
}
// Left: requirement text and assumptions. Right: property, result and what is not covered.
export function compareModel(result,sourceText,simSamples){
  return {
    left:{sourceText:sourceText==null?'unknown':sourceText,assumptions:(result.counterexample&&result.counterexample.assumptionRefs)||[]},
    right:{propertyRef:result.propertyRef==null?'unknown':result.propertyRef,status:result.normalizedStatus,
      acceptance:result.acceptance,outOfScope:result.outOfScope||[]},
    lanes:{formal:formalLane(result),simulation:simLane(simSamples)}}
}
