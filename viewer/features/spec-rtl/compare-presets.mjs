// Presets describe pane content only. Link approval and execution state remain
// controlled by the underlying records.
export const comparePresets = Object.freeze({
  'spec-rtl': {leftPattern:false,rightKind:'rtl'},
  'spec-pattern': {leftPattern:false,rightKind:'pattern'},
  'spec-sva': {leftPattern:false,rightKind:'sva'},
  'spec-test': {leftPattern:false,rightKind:'test'},
  'spec-evidence': {leftPattern:false,rightKind:'evidence'},
  'rtl-pattern': {leftRtl:true,leftPattern:false,rightKind:'pattern'},
  'rtl-sva': {leftRtl:true,leftPattern:false,rightKind:'sva'},
  'rtl-test': {leftRtl:true,leftPattern:false,rightKind:'test'},
  'rtl-evidence': {leftRtl:true,leftPattern:false,rightKind:'evidence'},
  'pattern-sva': {leftPattern:true,rightKind:'sva'},
  'pattern-test': {leftPattern:true,rightKind:'test'},
  'pattern-evidence': {leftPattern:true,rightKind:'evidence'}
})

// Choose a recorded checkpoint for inspection without changing review state.
export function initialComparisonCheckpoint(pattern, selectedPattern, selectedCheckpoint){
  if(!pattern || selectedCheckpoint || (selectedPattern && selectedPattern!==pattern.id))return null
  const checkpoint=pattern.expected?.[0]?.id
  return checkpoint?{pattern:pattern.id,checkpoint}:null
}

export function comparisonPreset(leftPattern,rightKind,manualLeft=false,leftKind=null){
  if(manualLeft)return Object.keys(comparePresets).find(key=>{
    const preset=comparePresets[key]
    return preset.leftRtl&&leftKind==='rtl'&&preset.rightKind===rightKind
  })||''
  return Object.keys(comparePresets).find(key=>{
    const preset=comparePresets[key]
    return !preset.leftRtl&&preset.leftPattern===leftPattern&&preset.rightKind===rightKind
  })||''
}
