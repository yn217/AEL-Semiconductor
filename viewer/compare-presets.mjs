// Presets describe pane content only. Link approval and execution state remain
// controlled by the underlying records.
export const comparePresets = Object.freeze({
  'spec-rtl': {leftPattern:false,rightKind:'rtl'},
  'spec-pattern': {leftPattern:false,rightKind:'pattern'},
  'spec-sva': {leftPattern:false,rightKind:'sva'},
  'pattern-sva': {leftPattern:true,rightKind:'sva'},
  'pattern-test': {leftPattern:true,rightKind:'test'},
  'pattern-evidence': {leftPattern:true,rightKind:'evidence'}
})

export function comparisonPreset(leftPattern,rightKind,manualLeft=false){
  if(manualLeft)return ''
  return Object.keys(comparePresets).find(key=>{
    const preset=comparePresets[key]
    return preset.leftPattern===leftPattern&&preset.rightKind===rightKind
  })||''
}
