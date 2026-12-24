import {WORK_CATEGORIES,WORK_MODES,modeLayout,modeForViewerTab,categoryOf} from '../viewer/components/work-modes.mjs'
import {workModeFor} from '../viewer/components/work-guide.mjs'
function check(ok,message){if(!ok)throw Error(message)}
const ids=Object.keys(WORK_MODES)
check(ids.length===7,'seven modes')
check(WORK_CATEGORIES.map(c=>c.label).join()==='仕様,設計,検証,レビュー','four categories')
for(const id of ids){
  const m=WORK_MODES[id]
  check(categoryOf(id),'every mode belongs to one category: '+id)
  check(m.navigator.length===3&&m.operations.length===3,'navigator and operations: '+id)
  for(const k of ['left','right','aux','label'])check(m[k],k+' defined: '+id)
  check(['operable','partial','unimplemented'].includes(m.support),'support value: '+id)
}
check(WORK_CATEGORIES.flatMap(c=>c.modes).sort().join()===[...ids].sort().join(),'categories cover each mode once')
// Only modes backed by an existing viewer tab may claim support.
for(const id of ids){
  const m=WORK_MODES[id]
  check((m.support==='unimplemented')===!m.viewerTab,'support matches real tab: '+id)
}
for(const id of ['spec-authoring','spec-gap','verification-impl','change-review']){
  const l=modeLayout(id)
  check(!l.usable&&!l.operable,'unimplemented mode not usable: '+id)
}
for(const tab of ['rtl','pattern','evidence']){
  const l=modeForViewerTab(tab)
  check(l&&l.usable&&workModeFor(tab)===tab,'derived from viewer tab: '+tab)
  check(!l.operable,'partial coverage is not shown as fully operable: '+tab)
}
check(modeForViewerTab('unknown')===null,'unknown tab yields null')
check(modeLayout('nope')===null,'unknown mode yields null')
check(categoryOf('nope')===null,'unknown category yields null')
check(modeForViewerTab('rtl').left==='仕様書'&&modeForViewerTab('rtl').right==='SystemVerilog','RTL layout')
console.log('Work modes: PASS')
