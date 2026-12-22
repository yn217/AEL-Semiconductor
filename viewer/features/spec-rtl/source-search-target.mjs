// The right pane uses one DOM region for RTL, specifications and tests.
export function rightSearchPane(kind){
  if(['rtl','spec','test'].includes(kind))return 'rtl'
  if(kind==='sva'||kind==='log')return 'verification'
  return null
}

export function usesRtlFilePicker(pane,file,kind){
  return pane==='rtl'&&(file?file.artifactKind==='rtl':kind==='rtl')
}
