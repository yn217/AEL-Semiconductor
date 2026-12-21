// Presets describe pane content only. Link approval and execution state remain
// controlled by the underlying records.
export const comparePresets = Object.freeze({
  'spec-rtl': {leftPattern:false,rightKind:'rtl'},
  'spec-pattern': {leftPattern:false,rightKind:'pattern'},
  'spec-sva': {leftPattern:false,rightKind:'sva'},
  'rtl-pattern': {leftRtl:true,leftPattern:false,rightKind:'pattern'},
  'pattern-sva': {leftPattern:true,rightKind:'sva'},
  'pattern-test': {leftPattern:true,rightKind:'test'},
  'pattern-evidence': {leftPattern:true,rightKind:'evidence'}
})

export function comparisonPreset(leftPattern,rightKind,manualLeft=false,leftKind=null){
  if(manualLeft)return leftKind==='rtl'&&rightKind==='pattern'?'rtl-pattern':''
  return Object.keys(comparePresets).find(key=>{
    const preset=comparePresets[key]
    return !preset.leftRtl&&preset.leftPattern===leftPattern&&preset.rightKind===rightKind
  })||''
}
