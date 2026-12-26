// The right pane uses one DOM region for RTL, specifications and tests.
export function rightSearchPane(kind){
  if(['rtl','spec','test'].includes(kind))return 'rtl'
  if(kind==='sva'||kind==='log')return 'verification'
  return null
}

export function usesRtlFilePicker(pane,file,kind){
  return pane==='rtl'&&(file?file.artifactKind==='rtl':kind==='rtl')
}

// Leave composition, AltGraph and editor shortcuts to the browser/input method.
export function sourceSearchShortcut(event){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||event.repeat||event.altKey||
    event.getModifierState?.('AltGraph')||Boolean(event.ctrlKey)===Boolean(event.metaKey)||
    String(event.key).toLowerCase()!=='f')return null
  return event.shiftKey?'global':'pane'
}
